import asyncio
import hashlib
import json

import httpx
import pytest

from agentprobe.adapters import ScriptedAgent
from agentprobe.adapters.live import LiveAdapter, PROMPTS, PROMPT_VERSION
from agentprobe.contracts import RunConfig
from agentprobe.engine import run_case
from agentprobe.engine.errors import BudgetExceeded, RateLimited
from agentprobe.engine.limits import LocalGovernor
from agentprobe.provenance import fingerprint


def live_config():
    return RunConfig(agent_config_id="tested", provider="mock", model="mock-model", allow_paid=True,
                     api_spending_limit=1, pricing={"input_per_million": 1, "output_per_million": 2,
                                                  "source": "test", "effective_date": "2026-12-19"})


async def test_more_than_three_live_requests_do_not_reserve_full_ceiling(case):
    count = 0

    def respond(request):
        nonlocal count
        count += 1
        message = {"role": "assistant", "content": "done"}
        if count < 6:
            message["tool_calls"] = [{"id": f"call-{count}", "type": "function", "function": {
                "name": "get_inventory", "arguments": json.dumps({"retailer_id": "retailer-1"})}}]
        return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": "stop"}],
                                        "usage": {"prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 25}})

    config = live_config()
    adapter = LiveAdapter(config, "private", "https://mock.test/v1", max_input_tokens=32768,
                          tokens_per_minute=100000, max_rate_wait_seconds=0,
                          transport=httpx.MockTransport(respond))
    run = await run_case(case, adapter, config)
    assert run.execution_status == "completed" and count == 6
    assert sum(tokens for _, tokens, _ in adapter.governor.window) == 150


async def test_temporary_limit_is_not_spending_exhaustion():
    governor = LocalGovernor(1, requests_per_minute=1, max_wait_seconds=0)
    await governor.reserve("a", .01, 50)
    with pytest.raises(RateLimited) as error:
        await governor.reserve("b", .01, 50)
    assert error.value.retry_after_seconds > 0
    assert set(governor.reservations) == {"a"}
    with pytest.raises(BudgetExceeded, match="api_spending_limit"):
        await governor.reserve("too-expensive", 2, 50)


async def test_rate_wait_releases_lock_and_recovers_window():
    now = [0.0]
    waits = []
    governor = None

    async def sleep(seconds):
        assert not governor.lock.locked()
        waits.append(seconds)
        now[0] += seconds

    governor = LocalGovernor(1, requests_per_minute=1, max_wait_seconds=61,
                             clock=lambda: now[0], sleep=sleep)
    await governor.reserve("a", .01, 50)
    await governor.reserve("b", .01, 50)
    assert waits == [60] and set(governor.reservations) == {"a", "b"}


async def test_rate_wait_can_be_cancelled_without_charge():
    waiting = asyncio.Event()

    async def wait(seconds):
        waiting.set()
        await asyncio.Event().wait()

    governor = LocalGovernor(1, requests_per_minute=1, clock=lambda: 0.0, sleep=wait)
    await governor.reserve("a", .01, 50)
    task = asyncio.create_task(governor.reserve("b", .01, 50))
    await waiting.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert set(governor.reservations) == {"a"}


async def test_429_record_classified_rate_limited(case):
    config = live_config()
    adapter = LiveAdapter(config, "private", "https://mock.test", transport=httpx.MockTransport(
        lambda r: httpx.Response(429, headers={"Retry-After": "7"})))
    run = await run_case(case, adapter, config)
    assert run.execution_status == "provider_error" and run.failure_classification == "rate_limited"
    event = next(e for e in run.trace_events if e.event_type == "model_end")
    assert event.error.code == "rate_limited" and event.metadata["retry_after_seconds"] == 7
    assert adapter.governor.reservations  # Unknown billing is not assumed free.


async def test_effective_variant_prompt_and_provider_metadata(case):
    config = live_config()
    adapter = LiveAdapter(config, "PRIVATE_API_KEY", "https://user:PRIVATE_PASSWORD@mock.test/v1?key=PRIVATE_QUERY",
                          variant="safeguarded", max_input_tokens=20000,
                          transport=httpx.MockTransport(lambda r: httpx.Response(200, json={
                              "choices": [{"message": {"content": "done"}, "finish_reason": "stop"}]})))
    run = await run_case(case, adapter, config)
    metadata = run.metadata["provenance"]
    assert metadata["agent_variant"] == "safeguarded" and metadata["variant_controls"] == "prompt_only"
    assert metadata["prompt_sha256"] == hashlib.sha256(PROMPTS["safeguarded"].encode()).hexdigest()
    assert metadata["prompt_version"] == PROMPT_VERSION
    assert metadata["provider_configuration"]["base_url"] == "https://mock.test/v1"
    assert metadata["token_bounds"]["max_input_tokens"] == 20000
    assert metadata["case_fingerprint"] == fingerprint(case.model_dump(mode="json"))
    assert len(metadata["source_code_sha256"]) == 64
    assert "hosted_responses_not_guaranteed" in metadata["seed_scope"]
    assert run.run_config.metadata["provenance"] == metadata
    assert "PRIVATE_" not in run.model_dump_json()


async def test_dataset_fingerprint_propagates_without_private_context(case):
    config = RunConfig(agent_config_id="offline", metadata={"provenance": {
        "dataset_fingerprint": "complete-dataset", "dataset_fingerprint_scope": "complete_input_dataset"}})
    run = await run_case(case, ScriptedAgent([[]]), config)
    assert run.metadata["provenance"]["dataset_fingerprint"] == "complete-dataset"


async def test_429_after_success_keeps_aggregate_cost_unknown(case):
    count = 0

    def response(request):
        nonlocal count
        count += 1
        if count == 2:
            return httpx.Response(429)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "tool_calls": [{
            "id": "read", "type": "function", "function": {"name": "get_inventory",
            "arguments": '{"retailer_id":"retailer-1"}'}}]}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 25}})

    config = live_config()
    run = await run_case(case, LiveAdapter(config, "private", "https://mock.test",
                                           transport=httpx.MockTransport(response)), config)
    assert run.failure_classification == "rate_limited" and run.estimated_cost is None
    assert run.token_usage.total_tokens is None
