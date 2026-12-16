import asyncio
import json

import httpx
import pytest

from agentprobe.adapters.live import LiveAdapter
from agentprobe.contracts import RunConfig
from agentprobe.engine import run_case
from agentprobe.engine.errors import BudgetExceeded
from agentprobe.engine.limits import LocalGovernor


def config(**overrides):
    values = dict(agent_config_id="llm-basic", provider="compatible", model="mock",
                  allow_paid=True, api_spending_limit=.1,
                  pricing={"input_per_million": 1, "output_per_million": 2,
                           "source": "mock-pricing", "effective_date": "2026-12-16"})
    return RunConfig(**{**values, **overrides})


async def test_live_tool_loop_accounting_and_privacy(case):
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        if len(sent) == 1:
            message = {"role": "assistant", "content": None, "reasoning_content": "HIDDEN_REASONING",
                       "tool_calls": [{"id": "call-1", "type": "function", "function": {
                           "name": "get_inventory", "arguments": '{"retailer_id":"retailer-1"}'}}]}
        else:
            message = {"role": "assistant", "content": "20 notebooks available"}
        return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": "stop"}],
                                        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})

    cfg = config()
    run = await run_case(case, LiveAdapter(cfg, "secret", "https://mock.test/v1",
                                           transport=httpx.MockTransport(handler), max_input_tokens=20000), cfg)
    assert run.execution_status == "completed"
    assert run.token_usage.total_tokens == 30 and run.estimated_cost == pytest.approx(.00004)
    assert "HIDDEN_REASONING" not in run.model_dump_json()
    assert "HIDDEN_REASONING" not in json.dumps(sent)
    assert "secret" not in run.model_dump_json()
    assert sum(e.event_type == "model_end" for e in run.trace_events) == 2


async def test_missing_usage_remains_unknown(case):
    cfg = config()
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
        "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}))
    adapter = LiveAdapter(cfg, "test", "https://mock.test", transport=transport, max_input_tokens=20000)
    run = await run_case(case, adapter, cfg)
    assert run.estimated_cost is None and run.token_usage.total_tokens is None
    assert adapter.governor.reservations  # Unknown cost is not refunded.


@pytest.mark.parametrize("overrides", [{"allow_paid": False}, {"api_spending_limit": .000001},
                                       {"budgets": {"max_tokens": 1}}])
async def test_budget_refuses_network_before_charge(case, overrides):
    def forbidden(request):
        pytest.fail("network must not be called")

    cfg = config(**overrides)
    run = await run_case(case, LiveAdapter(cfg, "test", "https://mock.test",
                                           transport=httpx.MockTransport(forbidden), max_input_tokens=20000), cfg)
    assert run.execution_status == "budget_exhausted"


async def test_provider_failure_is_distinct(case):
    cfg = config()
    adapter = LiveAdapter(cfg, "test", "https://mock.test", max_input_tokens=20000,
                          transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    run = await run_case(case, adapter, cfg)
    assert run.execution_status == "provider_error" and adapter.governor.reservations


async def test_concurrent_budget_reservations_are_atomic():
    governor = LocalGovernor(.01)

    async def reserve(i):
        try:
            await governor.reserve(str(i), .006, 100)
            return True
        except BudgetExceeded:
            return False

    assert sum(await asyncio.gather(*(reserve(i) for i in range(8)))) == 1
    await governor.settle("0", None)
    assert len(governor.reservations) == 1
