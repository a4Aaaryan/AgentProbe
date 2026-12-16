import asyncio
import json

from agentprobe.adapters import AgentAdapter, ScriptedAgent
from agentprobe.contracts import RunConfig, RunRecord, UserTurn
from agentprobe.engine import run_batch, run_case
from agentprobe.engine.runner import _run_case
from agentprobe.storage import RunStore


async def test_correlated_commit_order_and_persistence(case, order_args, tmp_path):
    run = await run_case(case, ScriptedAgent([[{"tool": "place_order", "arguments": order_args}]]),
                         RunConfig(agent_config_id="scripted"))
    assert run.execution_status == "completed"
    events = run.trace_events
    assert [e.event_type for e in events] == ["user_message", "tool_start", "state_mutation",
                                             "tool_end", "agent_message", "execution_end"]
    assert len({e.invocation_id for e in events[1:4]}) == 1
    assert events[2].state_before != events[2].state_after
    store = RunStore(tmp_path)
    store.save(run)
    store.save(run)
    assert store.load(run.run_id) == run
    lines = (tmp_path / "runs.jsonl").read_text().splitlines()
    assert len(lines) == 1 and RunRecord.model_validate_json(lines[0]) == run
    store.close()


class SlowAgent(AgentAdapter):
    async def respond(self, context, call_tool):
        await asyncio.sleep(1)
        return "late"


async def test_timeout_preserves_partial_trace(case):
    run = await run_case(case, SlowAgent(), RunConfig(agent_config_id="slow", timeout_seconds=.01))
    assert run.execution_status == "timed_out"
    assert [e.event_type for e in run.trace_events] == ["user_message", "execution_end"]


async def test_budget_preserves_first_write(case, order_args):
    run = await run_case(case, ScriptedAgent([[{"tool": "place_order", "arguments": order_args}] * 2]),
                         RunConfig(agent_config_id="scripted", budgets={"max_tool_calls": 1}))
    assert run.execution_status == "budget_exhausted" and len(run.final_state["orders"]) == 1


async def test_batch_isolation_and_repeats(case, order_args):
    runs = await run_batch([case] * 4, lambda: ScriptedAgent([[{"tool": "place_order", "arguments": order_args}]]),
                           RunConfig(agent_config_id="scripted", concurrency=2), repeats=2)
    assert len({r.run_id for r in runs}) == 8
    assert all(len(r.final_state["orders"]) == 1 for r in runs)
    assert {r.repetition_index for r in runs} == {0, 1}


async def test_no_private_data_leakage(case):
    case.expected_outcome = {"secret": "PRIVATE_SENTINEL"}
    case.metadata = {"secret": "PRIVATE_SENTINEL"}
    case.user_turns.append(UserTurn(user_text="FUTURE_SENTINEL"))

    class Inspect(AgentAdapter):
        async def respond(self, context, call_tool):
            assert "PRIVATE_SENTINEL" not in repr(context)
            if context.turn_index == 0:
                assert "FUTURE_SENTINEL" not in repr(context)
            return "ok"

    run = await run_case(case, Inspect(), RunConfig(agent_config_id="inspect"))
    assert run.execution_status == "completed"


async def test_injectable_clock(case):
    from datetime import datetime, timezone

    class FixedClock:
        def monotonic(self):
            return 1.0

        def now(self):
            return datetime(2026, 1, 1, tzinfo=timezone.utc)

    run = await _run_case(case, ScriptedAgent([[]]), RunConfig(agent_config_id="scripted"), clock=FixedClock())
    assert run.latency_ms == 0 and all(e.elapsed_ms == 0 for e in run.trace_events)
    assert json.loads(run.model_dump_json())["token_usage"] is None
