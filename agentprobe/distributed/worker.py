"""Offline workers. Automated abandoned-task recovery is the next milestone."""

import asyncio
import time
import uuid

from agentprobe.adapters import ReferenceAgent
from agentprobe.engine.runner import _run_case


async def execute_delivery(store, queue, message_id, task_id, worker_id):
    state, claim = await store.claim(task_id, worker_id, queue.namespace)
    if state == "completed":
        await queue.acknowledge(message_id)
        return "duplicate"
    if state == "busy":
        # Do not ACK another attempt's unfinished work. Stage 7B reclaims this.
        return "busy"
    config = claim.task.execution_config(claim.attempt_id, claim.generation, worker_id)
    run = await _run_case(claim.task.case, ReferenceAgent(), config, run_id=claim.attempt_id)
    run.repetition_index = claim.task.repetition_index
    run.metadata["distributed"] = dict(config.metadata["distributed"])
    if not await store.complete(claim, run):
        raise RuntimeError("logical result commit rejected; task remains unacknowledged")
    # Acknowledge only after the result transaction has committed durably.
    await queue.acknowledge(message_id)
    return "committed"


async def run_workers(store, queue, *, concurrency=1, stop_event=None, idle_exit_seconds=None, worker_id=None):
    if concurrency < 1 or idle_exit_seconds is not None and idle_exit_seconds <= 0:
        raise ValueError("invalid worker settings")
    stop_event = stop_event or asyncio.Event()
    worker_id = worker_id or uuid.uuid4().hex
    await store.initialize()
    await queue.initialize()
    counters = {"worker_id": worker_id, "deliveries": 0, "committed": 0, "duplicates": 0, "busy": 0}

    async def consumer(index):
        consumer_id = f"{worker_id}-{index}"
        last_delivery = time.monotonic()
        while not stop_event.is_set():
            delivery = await queue.receive(consumer_id)
            if delivery is None:
                if idle_exit_seconds is not None and time.monotonic() - last_delivery >= idle_exit_seconds:
                    return
                continue
            last_delivery = time.monotonic()
            counters["deliveries"] += 1
            outcome = await execute_delivery(store, queue, *delivery, consumer_id)
            counters[{"duplicate": "duplicates", "committed": "committed", "busy": "busy"}[outcome]] += 1

    workers = [asyncio.create_task(consumer(index)) for index in range(concurrency)]
    try:
        await asyncio.gather(*workers)
    finally:
        for worker in workers:
            if not worker.done():
                worker.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
    return counters
