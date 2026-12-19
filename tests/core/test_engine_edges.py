import asyncio
import signal

import pytest

from agentprobe.adapters import AgentAdapter, ScriptedAgent
from agentprobe.cli import shutdown_signals
from agentprobe.contracts import RunConfig
from agentprobe.engine import run_batch, run_case
from agentprobe.environments import RetailEnvironment
from agentprobe.storage import RunStore


class RaisesTimeout(AgentAdapter):
    async def respond(self, context, call_tool):
        raise TimeoutError("an adapter error, not the run deadline")


async def test_adapter_timeout_is_not_engine_deadline(case):
    run = await run_case(case, RaisesTimeout(), RunConfig(agent_config_id="timeout"))
    assert run.execution_status == "agent_error"


async def test_suppressed_cancellation_cannot_report_deadline_success(case):
    class Suppresses(AgentAdapter):
        async def respond(self, context, call_tool):
            try:
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                return "claimed success"

    run = await run_case(case, Suppresses(), RunConfig(agent_config_id="suppresses", timeout_seconds=.01))
    assert run.execution_status == "timed_out"


async def test_infrastructure_failure_cannot_be_swallowed(case, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("private internal error")

    monkeypatch.setattr(RetailEnvironment, "execute", broken)

    class Swallows(AgentAdapter):
        async def respond(self, context, call_tool):
            try:
                await call_tool("get_inventory", {"retailer_id": "retailer-1"})
            except Exception:
                pass
            return "claimed success"

    run = await run_case(case, Swallows(), RunConfig(agent_config_id="swallows"))
    assert run.execution_status == "infrastructure_error"
    assert "private internal error" not in run.model_dump_json()
    assert run.trace_events[-2].event_type == "tool_end"
    assert run.trace_events[-2].status == "failed"


async def test_stop_drains_active_runs_and_persists_before_next(case, tmp_path):
    stop = asyncio.Event()
    store = RunStore(tmp_path)
    seen = []

    def save(run):
        store.save(run)
        seen.append(run.run_id)
        stop.set()

    runs = await run_batch([case] * 10, lambda: ScriptedAgent([[]]),
                           RunConfig(agent_config_id="stop", concurrency=2), on_result=save,
                           stop_event=stop)
    assert 1 <= len(runs) <= 2
    assert len(seen) == len(runs) and all(store.load(r.run_id) == r for r in runs)
    store.close()


async def test_batch_persistence_failure_propagates(case):
    async def broken_save(run):
        raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        await run_batch([case] * 4, lambda: ScriptedAgent([[]]),
                        RunConfig(agent_config_id="disk-full", concurrency=2), on_result=broken_save)


async def test_signal_handler_requests_cooperative_stop_and_restores():
    stop = asyncio.Event()
    before = signal.getsignal(signal.SIGTERM)
    with shutdown_signals(stop):
        signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
        await asyncio.sleep(0)
        assert stop.is_set()
    assert signal.getsignal(signal.SIGTERM) == before


async def test_parallel_tool_calls_remain_correlated(case, order_args):
    class Parallel(AgentAdapter):
        async def respond(self, context, call_tool):
            await asyncio.gather(*(call_tool("place_order", {**order_args, "idempotency_key": str(i)}) for i in range(3)))
            return "ok"

    run = await run_case(case, Parallel(), RunConfig(agent_config_id="parallel"))
    assert run.execution_status == "completed" and len(run.final_state["orders"]) == 3
    for invocation in {e.invocation_id for e in run.trace_events if e.event_type == "tool_start"}:
        assert [e.event_type for e in run.trace_events if e.invocation_id == invocation] == ["tool_start", "state_mutation", "tool_end"]


async def test_environment_init_failure_classified(case):
    case.initial_state["inventory"]["retailer-1"]["product-1"] = -1
    run = await run_case(case, ScriptedAgent([[]]), RunConfig(agent_config_id="invalid-state"))
    assert run.execution_status == "infrastructure_error" and run.trace_events[-1].event_type == "execution_end"
