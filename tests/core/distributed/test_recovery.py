"""Recovery acceptance uses real services and SIGKILL of real worker processes."""

import asyncio
import json
import os
import sys
import time
import uuid
from dataclasses import replace
from pathlib import Path
from contextlib import asynccontextmanager

import pytest

from agentprobe.contracts import RunConfig
from agentprobe.distributed.models import make_tasks
from agentprobe.distributed.recovery import RecoveryPolicy
from agentprobe.io import load_runs

pytestmark = pytest.mark.skipif(os.environ.get("AGENTPROBE_INTEGRATION") != "1",
                                reason="requires real Redis/PostgreSQL")


@pytest.fixture
async def services():
    from agentprobe.distributed.settings import store_from_env, queue_from_env
    store, queue = store_from_env(), queue_from_env()
    store.policy = RecoveryPolicy(lease_seconds=1.2, heartbeat_seconds=.2, retry_base_seconds=.05,
                                  retry_cap_seconds=.1, reconcile_seconds=.1, republish_seconds=.15,
                                  pending_idle_ms=50)
    queue.namespace = "recovery-" + uuid.uuid4().hex
    queue.stream = f"agentprobe:{queue.namespace}:tasks"
    await store.initialize()
    await queue.initialize()
    yield store, queue
    await queue.close()


async def submit(services, case, repeats=1):
    store, queue = services
    case.user_turns[0].user_text = json.dumps({"tool": "place_order", "arguments": {
        "retailer_id": "retailer-1", "items": [{"product_id": "product-1", "quantity": 2}]}})
    tasks = make_tasks(uuid.uuid4().hex, [case], RunConfig(agent_config_id="recovery"), repeats)
    await store.submit(tasks, queue.namespace)
    await store.publish_pending(queue, batch_id=tasks[0].batch_id)
    return tasks


async def make_run(claim):
    from agentprobe.adapters import ReferenceAgent
    from agentprobe.engine.runner import _run_case
    config = claim.task.execution_config(claim.attempt_id, claim.generation, claim.worker_id)
    run = await _run_case(claim.task.case, ReferenceAgent(), config, run_id=claim.attempt_id)
    run.repetition_index = claim.task.repetition_index
    return run


@pytest.mark.parametrize("phase", ["claim", "execution", "commit"])
async def test_actual_process_termination_and_recovery(services, case, tmp_path, phase):
    from agentprobe.distributed.worker import run_workers
    store, queue = services
    task = (await submit(services, case))[0]
    marker = tmp_path / "crash-point"
    env = {**os.environ, "AGENTPROBE_DIST_LEASE_SECONDS": "1.2",
           "AGENTPROBE_DIST_HEARTBEAT_SECONDS": ".2"}
    child = await asyncio.create_subprocess_exec(sys.executable, str(Path(__file__).with_name("process_worker.py")),
        queue.namespace, phase, str(marker), env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        deadline = time.monotonic() + 20
        while not marker.exists():
            if child.returncode is not None or time.monotonic() > deadline:
                child.kill() if child.returncode is None else None
                output = await child.communicate()
                pytest.fail(f"worker never reached {phase}: {output!r}")
            await asyncio.sleep(.03)
        child.kill()  # SIGKILL, not an exception injected into the worker.
        await child.wait()
        assert child.returncode != 0
    finally:
        if child.returncode is None:
            child.kill()
            await child.wait()
    await asyncio.sleep(1.3)
    await run_workers(store, queue, concurrency=2, idle_exit_seconds=1)
    status = await store.status(task.batch_id)
    assert status["finished"] and status["committed_results"] == 1
    assert status["execution_attempts"] == (1 if phase == "commit" else 2)
    assert status["infrastructure_failed_attempts"] == (0 if phase == "commit" else 1)
    assert (await queue.client.xpending(queue.stream, queue.group))["pending"] == 0
    await store.export_jsonl(task.batch_id, tmp_path / "result.jsonl")
    run = load_runs(tmp_path / "result.jsonl")[0]
    assert len(run.final_state["orders"]) == 1
    assert run.final_state["inventory"]["retailer-1"]["product-1"] == 18


async def test_expiry_fences_stale_commit_and_renewal_with_concurrent_recovery(services, case):
    store, queue = services
    task = (await submit(services, case))[0]
    _, old = await store.claim(task.task_id, "old", queue.namespace)
    run = await make_run(old)
    await asyncio.sleep(1.3)
    assert not await store.renew(old)
    assert not await store.complete(old, run)  # Rejected even before another worker claims.
    recovered = await asyncio.gather(*(store.recover_expired(queue.namespace) for _ in range(5)))
    assert sum(recovered) == 1
    await asyncio.sleep(.06)
    claims = await asyncio.gather(*(store.claim(task.task_id, f"new-{i}", queue.namespace) for i in range(5)))
    fresh = [claim for state, claim in claims if state == "claimed"]
    assert len(fresh) == 1 and fresh[0].generation == old.generation + 1
    assert not await store.renew(old)
    assert not await store.complete(old, run)
    assert await store.complete(fresh[0], await make_run(fresh[0]))


async def test_heartbeats_keep_active_lease_and_duplicates_do_not_execute(services, case):
    from agentprobe.distributed.worker import execute_delivery
    store, queue = services
    task = (await submit(services, case))[0]
    delivery = await queue.receive("active")
    started = asyncio.Event()

    async def slow(case, adapter, config, **kwargs):
        from agentprobe.engine.runner import _run_case
        started.set()
        await asyncio.sleep(2)
        return await _run_case(case, adapter, config, **kwargs)

    active = asyncio.create_task(execute_delivery(store, queue, *delivery, "active", execute=slow))
    await started.wait()
    await asyncio.sleep(1.4)
    assert await store.recover_expired(queue.namespace) == 0
    assert (await store.reconcile(queue))["republished"] == 0
    duplicate = await queue.publish(task.task_id)
    assert await queue.receive("duplicate") == (duplicate, task.task_id)
    assert await execute_delivery(store, queue, duplicate, task.task_id, "duplicate") == "busy"
    assert await active == "committed"
    assert (await store.status(task.batch_id))["execution_attempts"] == 1


async def test_lost_redis_stream_is_reconciled_from_postgres(services, case):
    from agentprobe.distributed.worker import run_workers
    store, queue = services
    tasks = await submit(services, case, repeats=3)
    await queue.client.delete(queue.stream)  # Includes group/PEL, not just an unpublished outbox.
    await asyncio.sleep(.16)
    await run_workers(store, queue, concurrency=2, idle_exit_seconds=1)
    status = await store.status(tasks[0].batch_id)
    assert status["committed_results"] == status["execution_attempts"] == 3


@pytest.mark.parametrize("failure", ["exception", "engine"])
async def test_retry_exhaustion_preserves_evidence_and_finishes_batch(services, case, failure):
    from agentprobe.distributed.worker import run_workers
    from agentprobe.engine.runner import _run_case
    store, queue = services
    store.policy = replace(store.policy, max_attempts=2)
    task = (await submit(services, case))[0]

    async def broken(*args, **kwargs):
        if failure == "exception":
            raise OSError("private diagnostic must not enter generic CLI output")
        run = await _run_case(*args, **kwargs)
        run.execution_status = "infrastructure_error"
        run.failure_classification = "final_snapshot_failed"
        return run

    await run_workers(store, queue, idle_exit_seconds=1, execute=broken)
    status = await store.status(task.batch_id)
    assert status["states"] == {"exhausted": 1} and status["finished"]
    assert status["execution_attempts"] == status["infrastructure_failed_attempts"] == 2
    assert status["committed_results"] == 0
    async with await store.connect() as connection:
        rows = await (await connection.execute("SELECT state,diagnostics,evidence FROM agentprobe_attempts WHERE task_id=%s", (task.task_id,))).fetchall()
    assert all(row["state"] == "infrastructure_failed" for row in rows)
    if failure == "exception":
        assert all(row["evidence"] == {"exception_type": "OSError"} for row in rows)
    else:
        assert all(row["evidence"]["failure_classification"] == "final_snapshot_failed"
                   and row["evidence"]["trace_events"] for row in rows)


async def test_agent_failure_is_committed_without_infrastructure_retry(services, case):
    from agentprobe.distributed.worker import run_workers
    from agentprobe.engine.runner import _run_case
    store, queue = services
    task = (await submit(services, case))[0]

    async def agent_failure(*args, **kwargs):
        run = await _run_case(*args, **kwargs)
        run.execution_status = "agent_error"
        run.failure_classification = "agent_exception"
        return run

    await run_workers(store, queue, idle_exit_seconds=1, execute=agent_failure)
    status = await store.status(task.batch_id)
    assert status["committed_results"] == status["execution_attempts"] == 1
    assert status["infrastructure_failed_attempts"] == 0


async def test_cleanup_preserves_unresolved_and_removes_terminal_duplicates(services, case):
    store, queue = services
    tasks = await submit(services, case, repeats=2)
    for _ in tasks:
        await queue.receive("pending", block_ms=100)
    _, claim = await store.claim(tasks[0].task_id, "writer", queue.namespace)
    assert await store.complete(claim, await make_run(claim))
    await queue.publish(tasks[0].task_id)
    assert await queue.cleanup(store) == 2
    rows = await queue.client.xrange(queue.stream)
    assert len(rows) == 1 and rows[0][1]["task_id"] == tasks[1].task_id
    assert (await queue.client.xpending(queue.stream, queue.group))["pending"] == 1


async def test_graceful_stop_drains_and_does_not_claim_next_task(services, case):
    from agentprobe.distributed.worker import run_workers
    from agentprobe.engine.runner import _run_case
    store, queue = services
    tasks = await submit(services, case, repeats=2)
    stop = asyncio.Event()

    async def stopping(*args, **kwargs):
        stop.set()
        await asyncio.sleep(.1)
        return await _run_case(*args, **kwargs)

    await run_workers(store, queue, stop_event=stop, execute=stopping)
    status = await store.status(tasks[0].batch_id)
    assert status["states"] == {"completed": 1, "pending": 1}
    assert status["execution_attempts"] == 1


async def test_versioned_migration_preserves_stage7a_results(services, case):
    from psycopg import sql
    from psycopg.types.json import Jsonb
    from agentprobe.distributed.migrations import migrate
    from agentprobe.distributed.store import SCHEMA
    store, queue = services
    task = (await submit(services, case))[0]
    _, claim = await store.claim(task.task_id, "migration-fixture", queue.namespace)
    run = await make_run(claim)
    schema = "migration_" + uuid.uuid4().hex
    # Isolated transaction/schema represents a real, populated original Stage 7A database.
    async with await store.connect() as connection:
        await connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        await connection.execute(sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(schema)))
        await connection.execute(SCHEMA, prepare=False)
        await connection.execute("INSERT INTO agentprobe_batches(batch_id,namespace,manifest_fingerprint) VALUES (%s,%s,'old')", (task.batch_id, queue.namespace))
        await connection.execute("""INSERT INTO agentprobe_tasks(task_id,batch_id,case_id,agent_config_id,configuration_fingerprint,
            repetition_index,payload,state,generation) VALUES (%s,%s,%s,'recovery','old',0,%s,'completed',1)""",
            (task.task_id, task.batch_id, task.case.case_id, Jsonb(task.model_dump(mode="json"))))
        await connection.execute("INSERT INTO agentprobe_attempts(attempt_id,task_id,generation,worker_id,state) VALUES (%s,%s,1,'old','completed')", (claim.attempt_id, task.task_id))
        await connection.execute("INSERT INTO agentprobe_results(task_id,attempt_id,run_id,body) VALUES (%s,%s,%s,%s)", (task.task_id, claim.attempt_id, run.run_id, Jsonb(run.model_dump(mode="json"))))
        await migrate(connection, SCHEMA)
        await migrate(connection, SCHEMA)  # Idempotent restart.
        assert (await (await connection.execute("SELECT version FROM agentprobe_dist_schema")).fetchone())["version"] == 2
        row = await (await connection.execute("SELECT body FROM agentprobe_results")).fetchone()
        assert row["body"] == run.model_dump(mode="json")
        assert (await (await connection.execute("SELECT state FROM agentprobe_tasks")).fetchone())["state"] == "completed"
        await connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@asynccontextmanager
async def network_gate(host, port):
    """A real TCP interruption in front of the authenticated dependency, without mocks."""
    enabled = asyncio.Event()
    peers = set()

    async def handle(reader, writer):
        peers.add(writer)
        upstream = None
        try:
            if not enabled.is_set():
                return
            upstream_reader, upstream = await asyncio.open_connection(host, port)
            peers.add(upstream)

            async def copy(source, destination):
                while data := await source.read(65536):
                    destination.write(data)
                    await destination.drain()
            pipes = [asyncio.create_task(copy(reader, upstream)), asyncio.create_task(copy(upstream_reader, writer))]
            try:
                await asyncio.wait(pipes, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for pipe in pipes:
                    pipe.cancel()
                await asyncio.gather(*pipes, return_exceptions=True)
        except (ConnectionError, OSError):
            pass
        finally:
            for peer in (writer, upstream):
                if peer is not None:
                    peers.discard(peer)
                    peer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    try:
        yield enabled, server.sockets[0].getsockname()[1]
    finally:
        server.close()
        await server.wait_closed()
        for peer in list(peers):
            peer.close()


@pytest.mark.parametrize("dependency", ["redis", "postgres"])
async def test_real_dependency_temporary_unavailability_and_bounded_retries(services, dependency):
    from agentprobe.distributed.settings import password
    from agentprobe.distributed.worker import SERVICE_ERRORS, service_call
    from agentprobe.distributed.store import PostgresStore
    from redis.asyncio import Redis
    from redis.backoff import NoBackoff
    from redis.retry import Retry
    store, _ = services
    host = os.environ[f"AGENTPROBE_{dependency.upper()}_HOST"]
    port = 6379 if dependency == "redis" else 5432
    async with network_gate(host, port) as (enabled, proxy_port):
        client = Redis(host="127.0.0.1", port=proxy_port, password=password("REDIS"),
                       socket_timeout=.3, socket_connect_timeout=.3, retry=Retry(NoBackoff(), 0))
        proxy_store = PostgresStore("", host="127.0.0.1", port=proxy_port,
                                    dbname="agentprobe", user="agentprobe", password=password("POSTGRES"))
        calls = 0

        async def operation():
            nonlocal calls
            calls += 1
            if dependency == "redis":
                return await client.ping()
            async with await proxy_store.connect() as connection:
                return (await (await connection.execute("SELECT 1 AS ok")).fetchone())["ok"]

        async def restore():
            await asyncio.sleep(.3)
            enabled.set()

        try:
            restoration = asyncio.create_task(restore())
            assert await service_call(operation, replace(store.policy, service_retries=4, retry_cap_seconds=1))
            await restoration
            assert calls >= 2
            enabled.clear()
            calls = 0
            # Force a new connection: existing healthy connections otherwise keep working.
            await client.aclose()
            with pytest.raises(SERVICE_ERRORS):
                await service_call(operation, replace(store.policy, service_retries=2))
            assert calls == 2
        finally:
            await client.aclose()
