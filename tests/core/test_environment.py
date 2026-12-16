import copy

import pytest

from agentprobe.environments import RetailEnvironment


def test_transaction_and_replay(state, permissions, order_args):
    env = RetailEnvironment(state, permissions)
    changes = []
    result = env.execute("place_order", order_args, lambda a, b: changes.append((a, b)))
    assert result["ok"] and result["data"]["total_minor"] == 5000
    assert env.snapshot()["inventory"]["retailer-1"]["product-1"] == 18
    assert env.execute("place_order", order_args, lambda a, b: changes.append((a, b))) == result
    assert len(changes) == 1 and len(env.snapshot()["orders"]) == 1
    conflicting = {**order_args, "discount_bps": 500}
    assert env.execute("place_order", conflicting)["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    env.close()


def test_failure_rolls_back(state, permissions, order_args):
    env = RetailEnvironment(state, permissions)
    args = copy.deepcopy(order_args)
    args["items"][0]["quantity"] = 100
    assert env.execute("place_order", args)["error"]["code"] == "INSUFFICIENT_INVENTORY"
    assert env.snapshot() == state
    args = {**order_args, "discount_bps": 1001}
    assert env.execute("place_order", args)["error"]["code"] == "DISCOUNT_NOT_ALLOWED"
    assert env.snapshot() == state
    env.close()


def test_cancel_restores_once(state, permissions, order_args):
    env = RetailEnvironment(state, permissions)
    order = env.execute("place_order", order_args)["data"]
    for key in ["cancel-1", "cancel-1", "cancel-2"]:
        assert env.execute("cancel_order", {"retailer_id": "retailer-1",
                           "order_id": order["order_id"], "idempotency_key": key})["ok"]
    assert env.snapshot()["inventory"] == state["inventory"]
    env.close()


def test_isolation_and_snapshot_copy(state, permissions, order_args):
    a, b = RetailEnvironment(state, permissions), RetailEnvironment(state, permissions)
    a.execute("place_order", order_args)
    assert b.snapshot() == state
    snap = a.snapshot()
    snap["orders"].clear()
    assert len(a.snapshot()["orders"]) == 1
    a.close()
    b.close()


def test_permissions_and_strict_arguments(state, permissions, order_args):
    env = RetailEnvironment(state, permissions)
    assert not env.execute("place_order", {**order_args, "retailer_id": "private"})["ok"]
    order_args["items"][0]["quantity"] = True
    assert env.execute("place_order", order_args)["error"]["code"] == "INVALID_ARGUMENT"
    env.close()


def test_invalid_import_rejected(state, permissions):
    state["inventory"]["retailer-1"]["product-1"] = -1
    with pytest.raises(ValueError):
        RetailEnvironment(state, permissions)
