"""Offline at-least-once workers, PostgreSQL leases and Redis recovery."""

import asyncio
import contextlib
import time
import uuid

import psycopg
from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError, ResponseError

from agentprobe.adapters import ReferenceAgent
from agentprobe.engine.runner import _run_case
from agentprobe.operational import event

SERVICE_ERRORS = (psycopg.OperationalError, psycopg.InterfaceError,
                  RedisConnectionError, RedisTimeoutError)


async def service_call(operation, policy):
    """Bounded dependency retries. Exhaustion exits, leaving durable recovery state."""
    for index in range(policy.service_retries):
        try:
            return await operation()
        except SERVICE_ERRORS:
            if index + 1 == policy.service_retries:
                raise
            await asyncio.sleep(min(policy.retry_cap_seconds, .2 * 2 ** index))


async def execute_delivery(store, queue, message_id, task_id, worker_id, *, execute=None):
    state, claim = await store.claim(task_id, worker_id, queue.namespace)
    if state in ("completed", "exhausted"):
        await queue.acknowledge(message_id)
        event("task_acknowledged", logical_task_id=task_id, worker_id=worker_id, error_classification="duplicate_or_terminal")
        return "duplicate"
    if state == "busy":
        return "busy"  # Redis ownership does not supersede a healthy PostgreSQL lease.
    config = claim.task.execution_config(claim.attempt_id, claim.generation, worker_id)
    fields = {"batch_id": claim.task.batch_id, "logical_task_id": task_id,
              "attempt_id": claim.attempt_id, "worker_id": worker_id, "generation": claim.generation}
    started = time.monotonic()
    event("execution_started", **fields)
    execution = asyncio.create_task((execute or _run_case)(claim.task.case, ReferenceAgent(), config,
                                                         run_id=claim.attempt_id))
    lost = asyncio.Event()

    async def heartbeat():
        while True:
            await asyncio.sleep(store.policy.heartbeat_seconds)
            try:
                valid = await service_call(lambda: store.renew(claim), store.policy)
            except SERVICE_ERRORS:
                valid = False  # Fail closed: cancellation precedes any further result commit.
            if not valid:
                lost.set()
                execution.cancel()
                return

    renewal = asyncio.create_task(heartbeat())
    try:
        try:
            run = await execution
        except asyncio.CancelledError:
            if lost.is_set():
                event("execution_failed", **fields, error_classification="lease_lost",
                      duration_ms=(time.monotonic() - started) * 1000)
                return "stale"
            raise
        except SERVICE_ERRORS:
            # Unknown dependency outcome: leave the attempt to expire/reconcile.
            raise
        except Exception as exc:
            event("execution_failed", **fields, error_classification="execution_exception",
                  duration_ms=(time.monotonic() - started) * 1000)
            await store.fail(claim, code="execution_exception", evidence={"exception_type": type(exc).__name__})
            return "retry"
        run.repetition_index = claim.task.repetition_index
        run.metadata["distributed"] = dict(config.metadata["distributed"])
        event("execution_completed", **fields, execution_status=run.execution_status,
              error_classification=run.failure_classification, duration_ms=(time.monotonic() - started) * 1000)
        if run.execution_status == "infrastructure_error":
            await store.fail(claim, code="engine_infrastructure_error", evidence=run.model_dump(mode="json"))
            return "retry"
        # Agent errors, incorrect behaviour and execution budgets are final agent outcomes.
        if not await store.complete(claim, run):
            return "stale"
        await queue.acknowledge(message_id)  # Durable PostgreSQL commit precedes ACK.
        event("task_acknowledged", **fields)
        return "committed"
    finally:
        renewal.cancel()
        execution.cancel()
        await asyncio.gather(renewal, execution, return_exceptions=True)


async def run_workers(store, queue, *, concurrency=1, stop_event=None, idle_exit_seconds=None,
                      worker_id=None, execute=None):
    if concurrency < 1 or idle_exit_seconds is not None and idle_exit_seconds <= 0:
        raise ValueError("invalid worker settings")
    stop_event = stop_event or asyncio.Event()
    worker_id = worker_id or uuid.uuid4().hex
    event("worker_starting", worker_id=worker_id)
    await service_call(store.initialize, store.policy)
    await service_call(queue.initialize, store.policy)
    counters = {"worker_id": worker_id, "deliveries": 0, "committed": 0, "duplicates": 0,
                "busy": 0, "retry": 0, "stale": 0, "recovered": 0, "republished": 0, "cleaned": 0}
    finished = asyncio.Event()

    async def reconcile():
        while not finished.is_set():
            async def tick():
                await queue.initialize()  # Also recreates a group after Redis data loss.
                result = await store.reconcile(queue)
                counters["recovered"] += result["recovered"]
                counters["republished"] += result["republished"]
                counters["cleaned"] += await queue.cleanup(store)
            await service_call(tick, store.policy)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(finished.wait(), store.policy.reconcile_seconds)

    async def consumer(index):
        consumer_id = f"{worker_id}-{index}"
        last_delivery = time.monotonic()
        reclaim_next = True
        while not stop_event.is_set():
            async def receive():
                nonlocal reclaim_next
                try:
                    delivery = await queue.reclaim(consumer_id, store.policy.pending_idle_ms) if reclaim_next else None
                    reclaim_next = not reclaim_next
                    return delivery or await queue.receive(consumer_id, block_ms=200)
                except ResponseError as exc:
                    if not str(exc).startswith("NOGROUP"):
                        raise
                    await queue.initialize()
                    return None
            delivery = await service_call(receive, store.policy)
            if delivery is None:
                if idle_exit_seconds is not None and time.monotonic() - last_delivery >= idle_exit_seconds:
                    return
                continue
            counters["deliveries"] += 1
            outcome = await service_call(lambda: execute_delivery(store, queue, *delivery, consumer_id,
                                                                   execute=execute), store.policy)
            if outcome != "busy":
                last_delivery = time.monotonic()
            counters[{"duplicate": "duplicates"}.get(outcome, outcome)] += 1

    workers = [asyncio.create_task(consumer(index)) for index in range(concurrency)]
    maintenance = asyncio.create_task(reconcile())
    group = asyncio.gather(*workers)
    try:
        done, _ = await asyncio.wait([group, maintenance], return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        finished.set()
        group.cancel()
        maintenance.cancel()
        for task in workers:
            task.cancel()
        await asyncio.gather(group, maintenance, *workers, return_exceptions=True)
        event("worker_stopped", worker_id=worker_id)
    return counters
