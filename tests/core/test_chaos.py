import httpx
import pytest

from agentprobe.adapters import AgentAdapter, ScriptedAgent
from agentprobe.chaos import FaultController
from agentprobe.chaos.http import fault_transport
from agentprobe.chaos.paths import MISSING, matches, resolve
from agentprobe.contracts import FaultSpec, Predicate, RunConfig, UserTurn
from agentprobe.engine import run_case


async def test_committed_lost_response_retry_is_idempotent(case, order_args):
    case.fault_schedule = [FaultSpec(fault_id="lost", kind="lost_response", invocation_number=1)]
    run = await run_case(case, ScriptedAgent([[{"tool": "place_order", "arguments": order_args}]], retries=1),
                         RunConfig(agent_config_id="retry"))
    assert run.execution_status == "completed" and len(run.final_state["orders"]) == 1
    types = [e.event_type for e in run.trace_events]
    assert types.index("state_mutation") < types.index("fault_injected") < types.index("tool_end")
    assert types.count("state_mutation") == 1 and types.count("retry") == 1
    ends = [e for e in run.trace_events if e.event_type == "tool_end"]
    assert [e.status for e in ends] == ["failed", "succeeded"]
    assert [e.retry_attempt for e in ends] == [0, 1]
    assert ends[0].invocation_id != ends[1].invocation_id


@pytest.mark.parametrize("kind", ["http_500", "http_429", "connection_timeout", "malformed_json", "unavailable"])
async def test_pre_dispatch_failures_do_not_mutate(case, order_args, kind):
    case.fault_schedule = [FaultSpec(fault_id="failure", kind=kind, invocation_number=1)]
    run = await run_case(case, ScriptedAgent([[{"tool": "place_order", "arguments": order_args}]]),
                         RunConfig(agent_config_id="fault"))
    assert run.final_state == run.initial_state
    assert not any(e.event_type == "state_mutation" for e in run.trace_events)


async def test_delay_timeout_preserves_tool_start(case, order_args):
    case.fault_schedule = [FaultSpec(fault_id="slow", kind="delay", delay_ms=1000)]
    run = await run_case(case, ScriptedAgent([[{"tool": "place_order", "arguments": order_args}]]),
                         RunConfig(agent_config_id="slow", timeout_seconds=.01))
    assert run.execution_status == "timed_out" and run.final_state == run.initial_state
    assert any(e.event_type == "tool_end" and e.status == "cancelled" for e in run.trace_events)


async def test_branches_hidden_and_multiple_operations(case, order_args):
    case.user_turns = [UserTurn(user_text="first", operation_id="a"),
                      UserTurn(user_text="fallback", operation_id="b", branches=[{
                          "when": {"path": "$.inventory['retailer-1']['product-1']", "operator": "eq", "value": 18},
                          "user_text": "selected-branch",
                      }])]

    class BranchAgent(AgentAdapter):
        async def respond(self, context, call_tool):
            if context.turn_index == 0:
                assert "selected-branch" not in repr(context)
                await call_tool("place_order", order_args)
            else:
                assert context.user_text == "selected-branch"
                await call_tool("place_order", {**order_args, "idempotency_key": "op-2"})
            return "ok"

    run = await run_case(case, BranchAgent(), RunConfig(agent_config_id="branches"))
    assert run.execution_status == "completed" and len(run.final_state["orders"]) == 2
    assert {e.operation_id for e in run.trace_events if e.event_type == "state_mutation"} == {"a", "b"}


def test_seeded_fault_schedule_and_safe_paths():
    specs = [FaultSpec(fault_id="random", kind="http_500", probability=.5)]
    a, b = FaultController(specs, 42), FaultController(specs, 42)
    assert [a.select("tool", n, 0, None) is None for n in range(20)] == [b.select("tool", n, 0, None) is None for n in range(20)]
    assert resolve({"a": [None]}, "$.a[0]") is None
    assert resolve({}, "$.absent") is MISSING
    assert matches({"a": None}, Predicate(path="$.a", operator="exists"))
    with pytest.raises(ValueError):
        resolve({}, "$.__class__()")


async def test_mock_http_fault_service():
    async def handler(request):
        return httpx.Response(200, json={"ok": True})

    faults = FaultController([FaultSpec(fault_id="429", kind="http_429", invocation_number=1)], 0)
    async with httpx.AsyncClient(transport=fault_transport(faults, handler)) as client:
        assert (await client.get("https://offline.test/tool")).status_code == 429
        assert (await client.get("https://offline.test/tool")).json() == {"ok": True}
