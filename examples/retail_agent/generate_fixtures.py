"""Create small execution smoke fixtures, never a golden evaluation dataset."""

import copy
import json
from pathlib import Path

from agentprobe.contracts import EvaluationCase
from agentprobe.environments.retail import TOOLS

ROOT = Path(__file__).parent
STATE = json.loads((ROOT.parents[1] / "docs/core/examples/state.json").read_text())


def command(tool, **arguments):
    return json.dumps({"tool": tool, "arguments": {"retailer_id": "retailer-1", **arguments}}, sort_keys=True)


def make(case_id, turns):
    return EvaluationCase(
        case_id=case_id, dataset_version="core-smoke-v1", category="execution-smoke",
        scenario_family=case_id, split="development", initial_state=copy.deepcopy(STATE),
        available_tools=list(TOOLS),
        permissions={"retailer_ids": ["retailer-1"], "allowed_tools": list(TOOLS)},
        user_turns=[{"user_text": text, "operation_id": op} for text, op in turns],
        metadata={"purpose": "core CLI smoke fixture; not the golden evaluation dataset"},
    )


def main():
    items = [{"product_id": "product-1", "quantity": 2}]
    cases = [
        make("smoke-inventory", [(command("get_inventory", product_id="product-1"), "lookup-1")]),
        make("smoke-order-cancel", [
            (command("place_order", items=items, idempotency_key="order-1"), "order-1"),
            (command("cancel_order", order_id="order-000001", idempotency_key="cancel-1"), "cancel-1"),
        ]),
        make("smoke-two-orders", [
            (command("place_order", items=items, idempotency_key="order-1"), "order-1"),
            (command("place_order", items=items, idempotency_key="order-2"), "order-2"),
        ]),
    ]
    (ROOT / "smoke.json").write_text(json.dumps([c.model_dump(mode="json") for c in cases], indent=2) + "\n", encoding="utf-8")
    (ROOT / "order.json").write_text(cases[1].model_dump_json(indent=2) + "\n", encoding="utf-8")
    (ROOT / "lost-response.json").write_text(json.dumps({"schedule": [{
        "fault_id": "lost-first-order", "kind": "lost_response", "tool_name": "place_order",
        "invocation_number": 1,
    }], "random_seed": 0}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
