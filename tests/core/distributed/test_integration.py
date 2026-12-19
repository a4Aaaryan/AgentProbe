"""Real Redis/PostgreSQL tests, enabled only in the explicit service test job."""

import asyncio
import os
import uuid
import json

import pytest

from agentprobe.contracts import RunConfig
from agentprobe.distributed.models import make_tasks
from agentprobe.io import load_runs

pytestmark = pytest.mark.skipif(os.environ.get("AGENTPROBE_INTEGRATION") != "1",
                                reason="requires explicit real Redis/PostgreSQL services")


@pytest.fixture
async def services():
    from agentprobe.distributed.settings import store_from_env, queue_from_env
    store, queue = store_from_env(), queue_from_env()
    queue.namespace = "test-" + uuid.uuid4().hex
    queue.stream = f"agentprobe:{queue.namespace}:tasks"
    await store.initialize()
    await queue.initialize()
    yield store, queue
    await queue.close()


async def test_postgres_batch_idempotency_and_configuration_conflict(services, case):
    store, queue = services
    batch = uuid.uuid4().hex
    tasks = make_tasks(batch, [case], RunConfig(agent_config_id="ref"), repeats=2)
    await asyncio.gather(*(store.submit(tasks, queue.namespace) for _ in range(3)))
    assert (await store.status(batch))["total_tasks"] == 2
    with pytest.raises(ValueError, match="different submission"):
        await store.submit(make_tasks(batch, [case], RunConfig(agent_config_id="changed")), queue.namespace)


async def test_durable_outbox_recovers_failed_publication(services, case):
    store, queue = services
    batch = uuid.uuid4().hex
    tasks = make_tasks(batch, [case], RunConfig(agent_config_id="outbox"))
    await store.submit(tasks, queue.namespace)

    class Fails:
        namespace = queue.namespace

        async def publish(self, task_id):
            raise ConnectionError("simulated publication failure")

    with pytest.raises(ConnectionError):
        await store.publish_pending(Fails(), batch_id=batch)
    assert (await store.status(batch))["unpublished_tasks"] == 1
    assert await store.publish_pending(queue, batch_id=batch) == 1
    assert await store.publish_pending(queue, batch_id=batch) == 0


async def test_concurrent_workers_unique_results_isolation_and_demand_export(services, case, tmp_path):
    from agentprobe.distributed.worker import run_workers
    store, queue = services
    case.user_turns[0].user_text = json.dumps({"tool": "place_order", "arguments": {
        "retailer_id": "retailer-1", "items": [{"product_id": "product-1", "quantity": 2}],
        "idempotency_key": "same-key-isolated-per-attempt"}})
    batch = uuid.uuid4().hex
    tasks = make_tasks(batch, [case], RunConfig(agent_config_id="concurrent"), repeats=8)
    await store.submit(tasks, queue.namespace)
    await store.publish_pending(queue, batch_id=batch)
    # Deliberate duplicate deliveries must not create more logical results.
    await queue.publish(tasks[0].task_id)
    await queue.publish(tasks[0].task_id)
    await asyncio.gather(*(run_workers(store, queue, concurrency=2, worker_id=f"process-{i}",
                                      idle_exit_seconds=1) for i in range(2)))
    status = await store.status(batch)
    assert status["committed_results"] == status["execution_attempts"] == 8
    assert status["states"] == {"completed": 8}
    path = tmp_path / "on-demand.jsonl"
    assert await store.export_jsonl(batch, path) == 8
    runs = load_runs(path)
    assert len({r.run_id for r in runs}) == 8
    assert all(len(r.final_state["orders"]) == 1 for r in runs)
    assert all(r.final_state["inventory"]["retailer-1"]["product-1"] == 18 for r in runs)
    assert {r.metadata["distributed"]["logical_task_id"] for r in runs} == {t.task_id for t in tasks}


async def test_commit_is_immutable_for_duplicate_claim(services, case, tmp_path):
    from agentprobe.adapters import ReferenceAgent
    from agentprobe.engine.runner import _run_case
    store, queue = services
    task = make_tasks(uuid.uuid4().hex, [case], RunConfig(agent_config_id="immutable"))[0]
    await store.submit([task], queue.namespace)
    state, claim = await store.claim(task.task_id, "owner", queue.namespace)
    assert state == "claimed"
    state, _ = await store.claim(task.task_id, "duplicate", queue.namespace)
    assert state == "busy"
    run = await _run_case(task.case, ReferenceAgent(), task.execution_config(claim.attempt_id, claim.generation, "owner"), run_id=claim.attempt_id)
    assert await store.complete(claim, run)
    original_response = run.final_agent_response
    run.final_agent_response = "must not overwrite committed response"
    assert not await store.complete(claim, run)
    assert (await store.status(task.batch_id))["execution_attempts"] == 1
    await store.export_jsonl(task.batch_id, tmp_path / "immutable.jsonl")
    assert load_runs(tmp_path / "immutable.jsonl")[0].final_agent_response == original_response


async def test_intentional_batches_keep_independent_logical_results(services, case, tmp_path):
    from agentprobe.distributed.worker import run_workers
    store, queue = services
    batches = [uuid.uuid4().hex, uuid.uuid4().hex]
    config = RunConfig(agent_config_id="same-config")
    for batch in batches:
        await store.submit(make_tasks(batch, [case], config), queue.namespace)
        await store.publish_pending(queue, batch_id=batch)
    await run_workers(store, queue, concurrency=2, idle_exit_seconds=1)
    exported = []
    for batch in batches:
        assert (await store.status(batch))["committed_results"] == 1
        await store.export_jsonl(batch, tmp_path / f"{batch}.jsonl")
        exported.append(load_runs(tmp_path / f"{batch}.jsonl")[0])
    assert exported[0].run_id != exported[1].run_id
    assert exported[0].metadata["distributed"]["logical_task_id"] != exported[1].metadata["distributed"]["logical_task_id"]
