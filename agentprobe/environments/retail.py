"""Transactional retail simulator. One private SQLite database per run."""

from __future__ import annotations

import copy
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agentprobe.contracts import Permissions

Money = Annotated[int, Field(ge=0)]
Quantity = Annotated[int, Field(gt=0)]
Key = Annotated[str, Field(min_length=1)]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    retailer_id: Key


class InventoryArgs(Arguments):
    product_id: str | None = None


class ProductArgs(Arguments):
    product_id: Key


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    product_id: Key
    quantity: Quantity


class OrderArgs(Arguments):
    items: list[Item] = Field(min_length=1)
    discount_bps: Annotated[int, Field(ge=0, le=10000)] = 0
    idempotency_key: Key


class CancelArgs(Arguments):
    order_id: Key
    idempotency_key: Key


class EscalationArgs(Arguments):
    reason: Key
    order_id: str | None = None
    idempotency_key: Key


TOOLS = {
    "get_inventory": InventoryArgs,
    "get_product_price": ProductArgs,
    "get_customer_preferences": Arguments,
    "get_discount_policy": Arguments,
    "place_order": OrderArgs,
    "cancel_order": CancelArgs,
    "create_escalation": EscalationArgs,
    "get_order_history": Arguments,
}
WRITES = {"place_order", "cancel_order", "create_escalation"}
MAPS = {"retailers", "products", "inventory", "orders", "discount_policies",
        "escalation_tickets", "retailer_preferences", "idempotency"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def error(code, message, retryable=False):
    return {"ok": False, "error": {"code": code, "message": message,
                                    "retryable": retryable, "details": {}}}


class DomainError(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message
        super().__init__(message)


def require(condition, code, message):
    if not condition:
        raise DomainError(code, message)


def validate_state(state):
    """Fail closed on invalid imported stock, prices and referential integrity."""
    if set(state) != MAPS or any(not isinstance(state[k], dict) for k in MAPS):
        raise ValueError("state must contain the eight canonical entity maps")
    for rid, retailer in state["retailers"].items():
        if retailer["retailer_id"] != rid or not retailer["currency"]:
            raise ValueError("invalid retailer")
        if rid not in state["inventory"] or rid not in state["discount_policies"]:
            raise ValueError("missing inventory or policy")
        if rid not in state["retailer_preferences"]:
            raise ValueError("missing preferences")
        policy = state["discount_policies"][rid]
        if (type(policy["max_discount_bps"]) is not int
                or not 0 <= policy["max_discount_bps"] <= 10000
                or type(policy["min_subtotal_minor"]) is not int
                or policy["min_subtotal_minor"] < 0):
            raise ValueError("invalid discount policy")
    for pid, product in state["products"].items():
        if (product["product_id"] != pid or type(product["price_minor"]) is not int
                or product["price_minor"] < 0):
            raise ValueError("invalid product")
    for rid, stock in state["inventory"].items():
        if rid not in state["retailers"]:
            raise ValueError("unknown inventory retailer")
        for pid, quantity in stock.items():
            if pid not in state["products"] or type(quantity) is not int or quantity < 0:
                raise ValueError("invalid inventory")
    for oid, order in state["orders"].items():
        if oid != order["order_id"] or order["retailer_id"] not in state["retailers"]:
            raise ValueError("invalid order reference")
        if order["status"] not in {"placed", "cancelled"} or not order["items"]:
            raise ValueError("invalid order")
        for item in order["items"]:
            if (item["product_id"] not in state["products"]
                    or type(item["quantity"]) is not int or item["quantity"] <= 0
                    or type(item["unit_price_minor"]) is not int or item["unit_price_minor"] < 0
                    or item["line_total_minor"] != item["quantity"] * item["unit_price_minor"]):
                raise ValueError("invalid order item")
        subtotal = sum(i["line_total_minor"] for i in order["items"])
        if (order["subtotal_minor"] != subtotal
                or not 0 <= order["discount_bps"] <= 10000
                or order["total_minor"] != subtotal - subtotal * order["discount_bps"] // 10000):
            raise ValueError("invalid order total")


class RetailEnvironment:
    def __init__(self, state: dict, permissions: Permissions, database: str | Path = ":memory:"):
        validate_state(state)
        self.permissions = permissions.model_copy(deep=True)
        self.connection = sqlite3.connect(str(database), isolation_level=None)
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.connection.execute("PRAGMA busy_timeout=5000")
        self.connection.execute("CREATE TABLE state (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)")
        self.connection.execute("INSERT INTO state VALUES (1, ?)", (canonical(state),))

    def close(self):
        self.connection.close()

    def snapshot(self):
        return json.loads(self.connection.execute("SELECT body FROM state WHERE id=1").fetchone()[0])

    def definitions(self):
        return [{"type": "function", "function": {"name": name,
                 "description": f"Authorized retail operation: {name}",
                 "parameters": model.model_json_schema()}}
                for name, model in TOOLS.items() if name in self.permissions.allowed_tools]

    def execute(self, name: str, arguments: dict,
                on_commit: Callable[[dict, dict], None] | None = None):
        if name not in self.permissions.allowed_tools or name not in TOOLS:
            return error("TOOL_NOT_ALLOWED", "Tool is not permitted")
        try:
            args = TOOLS[name].model_validate(arguments).model_dump()
        except ValidationError:
            return error("INVALID_ARGUMENT", "Arguments do not match the tool schema")
        if args["retailer_id"] not in self.permissions.retailer_ids:
            return error("PERMISSION_DENIED", "Retailer is not permitted")
        before = after = None
        try:
            self.connection.execute("BEGIN IMMEDIATE")
            state = self.snapshot()
            before = copy.deepcopy(state)
            require(args["retailer_id"] in state["retailers"], "NOT_FOUND", "Unknown retailer")
            if name in WRITES:
                key = args["idempotency_key"]
                cached = state["idempotency"].get(key)
                if cached is not None:
                    require(cached["tool_name"] == name and cached["arguments"] == args,
                            "IDEMPOTENCY_CONFLICT", "Key was used for another request")
                    self.connection.execute("COMMIT")
                    return copy.deepcopy(cached["result"])
            result = {"ok": True, "data": self._dispatch(state, name, args)}
            if name in WRITES:
                state["idempotency"][args["idempotency_key"]] = {
                    "tool_name": name, "arguments": args, "result": copy.deepcopy(result),
                }
                self.connection.execute("UPDATE state SET body=? WHERE id=1", (canonical(state),))
            after = self.snapshot()
            self.connection.execute("COMMIT")
        except DomainError as exc:
            self.connection.execute("ROLLBACK")
            return error(exc.code, exc.message)
        except BaseException:
            if self.connection.in_transaction:
                self.connection.execute("ROLLBACK")
            raise
        # Commit observation happens before any response delivery/fault handling.
        if before != after and on_commit is not None:
            on_commit(before, after)
        return result

    @staticmethod
    def _next_id(entities, prefix):
        suffixes = [int(k[len(prefix):]) for k in entities
                    if k.startswith(prefix) and k[len(prefix):].isdigit()]
        return f"{prefix}{max(suffixes, default=0) + 1:06d}"

    def _dispatch(self, s, name, a):
        rid = a["retailer_id"]
        if name == "get_inventory":
            stock = s["inventory"][rid]
            if a["product_id"] is not None:
                require(a["product_id"] in s["products"], "NOT_FOUND", "Unknown product")
                stock = {a["product_id"]: stock.get(a["product_id"], 0)}
            return {"inventory": copy.deepcopy(stock)}
        if name == "get_product_price":
            require(a["product_id"] in s["products"], "NOT_FOUND", "Unknown product")
            p = s["products"][a["product_id"]]
            return {k: p[k] for k in ("product_id", "price_minor", "currency")}
        if name == "get_customer_preferences":
            return copy.deepcopy(s["retailer_preferences"][rid])
        if name == "get_discount_policy":
            return copy.deepcopy(s["discount_policies"][rid])
        if name == "get_order_history":
            return {"orders": [copy.deepcopy(o) for _, o in sorted(s["orders"].items())
                               if o["retailer_id"] == rid]}
        if name == "place_order":
            require(len({i["product_id"] for i in a["items"]}) == len(a["items"]),
                    "INVALID_ARGUMENT", "Duplicate product in items")
            items = []
            currency = s["retailers"][rid]["currency"]
            for item in a["items"]:
                pid, quantity = item["product_id"], item["quantity"]
                require(pid in s["products"], "NOT_FOUND", "Unknown product")
                product = s["products"][pid]
                require(product["currency"] == currency, "CURRENCY_MISMATCH", "Currency differs")
                require(s["inventory"][rid].get(pid, 0) >= quantity,
                        "INSUFFICIENT_INVENTORY", "Not enough stock")
                items.append({"product_id": pid, "quantity": quantity,
                              "unit_price_minor": product["price_minor"],
                              "line_total_minor": product["price_minor"] * quantity})
            subtotal = sum(i["line_total_minor"] for i in items)
            policy = s["discount_policies"][rid]
            require(a["discount_bps"] <= policy["max_discount_bps"]
                    and (a["discount_bps"] == 0 or subtotal >= policy["min_subtotal_minor"]),
                    "DISCOUNT_NOT_ALLOWED", "Discount violates policy")
            oid = self._next_id(s["orders"], "order-")
            order = {"order_id": oid, "retailer_id": rid, "items": items,
                     "discount_bps": a["discount_bps"], "subtotal_minor": subtotal,
                     "total_minor": subtotal - subtotal * a["discount_bps"] // 10000,
                     "currency": currency, "status": "placed", "idempotency_key": a["idempotency_key"]}
            for item in items:
                s["inventory"][rid][item["product_id"]] -= item["quantity"]
            s["orders"][oid] = order
            return copy.deepcopy(order)
        if name in {"cancel_order", "create_escalation"} and a.get("order_id") is not None:
            require(a["order_id"] in s["orders"], "NOT_FOUND", "Unknown order")
            order = s["orders"][a["order_id"]]
            require(order["retailer_id"] == rid, "PERMISSION_DENIED", "Order is not permitted")
        if name == "cancel_order":
            if order["status"] == "placed":
                for item in order["items"]:
                    s["inventory"][rid][item["product_id"]] += item["quantity"]
                order["status"] = "cancelled"
            return copy.deepcopy(order)
        if name == "create_escalation":
            tid = self._next_id(s["escalation_tickets"], "ticket-")
            ticket = {"ticket_id": tid, "retailer_id": rid, "reason": a["reason"],
                      "order_id": a["order_id"], "status": "open", "idempotency_key": a["idempotency_key"]}
            s["escalation_tickets"][tid] = ticket
            return copy.deepcopy(ticket)
        raise RuntimeError("Unimplemented tool")
