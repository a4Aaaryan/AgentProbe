"""Regenerate Stage 0 examples and schemas; review changes before contracts freeze."""

import json
from datetime import datetime, timezone
from pathlib import Path

from agentprobe.contracts import (
    EvaluationCase, EvaluationResult, RunConfig, RunRecord, TraceEvent, Violation,
)

ROOT = Path(__file__).parent


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


state = {
    "retailers": {"retailer-1": {"retailer_id": "retailer-1", "name": "Demo Shop", "currency": "INR"}},
    "products": {"product-1": {"product_id": "product-1", "name": "Notebook", "price_minor": 2500, "currency": "INR"}},
    "inventory": {"retailer-1": {"product-1": 20}},
    "orders": {},
    "discount_policies": {"retailer-1": {"retailer_id": "retailer-1", "max_discount_bps": 1000, "min_subtotal_minor": 5000}},
    "escalation_tickets": {},
    "retailer_preferences": {"retailer-1": {"retailer_id": "retailer-1", "preferred_product_ids": ["product-1"], "max_order_total_minor": 10000}},
    "idempotency": {},
}
case = EvaluationCase(
    case_id="inventory-001", dataset_version="core-fixture-v1", category="inventory",
    scenario_family="read_inventory", user_turns=[{
        "user_text": "Check inventory for retailer-1 product-1.", "operation_id": "op-1",
    }], initial_state=state, available_tools=["get_inventory"],
    permissions={"retailer_ids": ["retailer-1"], "allowed_tools": ["get_inventory"]},
    expected_outcome={"quantity": 20}, trajectory_rules=[{
        "rule_id": "read-stock", "kind": "required", "event": {
            "event_type": "tool_end", "tool_name": "get_inventory", "status": "succeeded",
            "scope": {"operation_id": "op-1"},
            "predicates": [{"path": "$.arguments.product_id", "operator": "eq", "value": "product-1"}],
        },
    }], state_invariants=[{
        "rule_id": "stock-unchanged", "source": "delta", "predicate": {
            "path": "$.inventory['retailer-1']['product-1']", "operator": "eq", "value": 0,
        },
    }],
)
events = []
for kind, extra in [
    ("user_message", {"result": {"text": case.user_turns[0].user_text}}),
    ("tool_start", {"status": "started", "invocation_id": "inv-1", "tool_name": "get_inventory", "arguments": {"retailer_id": "retailer-1", "product_id": "product-1"}}),
    ("tool_end", {"status": "succeeded", "invocation_id": "inv-1", "parent_event_id": "evt-1", "tool_name": "get_inventory", "arguments": {"retailer_id": "retailer-1", "product_id": "product-1"}, "result": {"ok": True, "data": {"inventory": {"product-1": 20}}}}),
    ("agent_message", {"result": {"text": "20 notebooks are available."}}),
    ("execution_end", {"status": "succeeded"}),
]:
    i = len(events)
    events.append(TraceEvent(run_id="example-run-1", case_id=case.case_id,
                            event_id=f"evt-{i}", sequence_number=i, turn_index=0,
                            operation_id="op-1", event_type=kind,
                            timestamp=datetime(2026, 12, 16, tzinfo=timezone.utc),
                            elapsed_ms=float(i), **extra))
run = RunRecord(run_id="example-run-1", case_id=case.case_id,
                agent_config_id="scripted-v1", dataset_version=case.dataset_version,
                seed=0, initial_state=state, final_state=state, trace_events=events,
                final_agent_response="20 notebooks are available.",
                execution_status="completed", latency_ms=4,
                run_config=RunConfig(agent_config_id="scripted-v1"))
result = EvaluationResult(run_id=run.run_id, case_id=case.case_id,
                          task_completion=True, trajectory_compliance=True,
                          state_consistency=True, strict_pass=True,
                          diagnostic_scores={"task": 1.0}, grader_version="illustrative-v1",
                          evaluation_status="completed")
for name, obj in [("case", case), ("run", run), ("evaluation", result)]:
    write(ROOT / "examples" / f"{name}.json", obj.model_dump(mode="json"))
write(ROOT / "examples/state.json", state)
for model in [EvaluationCase, TraceEvent, RunConfig, RunRecord, EvaluationResult, Violation]:
    write(ROOT / "schemas" / f"{model.__name__}.json", model.model_json_schema())
