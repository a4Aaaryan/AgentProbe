"""Instrument the real offline worker without changing its execution path."""

import asyncio
import json
import sys
import time
from pathlib import Path

from agentprobe.cli import shutdown_signals
from agentprobe.distributed.settings import store_from_env, queue_from_env
from agentprobe.distributed.worker import run_workers
from agentprobe.engine.runner import _run_case


async def main():
    directory, index = Path(sys.argv[1]), sys.argv[2]
    store, queue = store_from_env(), queue_from_env()
    metrics, queue_metrics = {}, {}

    def instrument(target, name, destination):
        original = getattr(target, name)

        async def measured(*args, **kwargs):
            started = time.perf_counter()
            try:
                return await original(*args, **kwargs)
            finally:
                item = destination.setdefault(name, {"calls": 0, "seconds": 0})
                item["calls"] += 1
                item["seconds"] += time.perf_counter() - started
        setattr(target, name, measured)

    for name in ("connect", "claim", "complete", "renew", "reconcile"):
        instrument(store, name, metrics)
    for name in ("receive", "reclaim", "acknowledge", "publish", "cleanup"):
        instrument(queue, name, queue_metrics)

    async def execute(*args, **kwargs):
        wall, cpu = time.perf_counter(), time.process_time()
        run = await _run_case(*args, **kwargs)
        run.metadata["benchmark"] = {"engine_wall_seconds": time.perf_counter() - wall,
                                      "engine_process_cpu_seconds": time.process_time() - cpu}
        return run

    stop = asyncio.Event()
    try:
        await store.initialize()
        await queue.initialize()
        (directory / f"ready-{index}").touch()
        with shutdown_signals(stop):
            while not (directory / "start").exists() and not stop.is_set():
                await asyncio.sleep(.01)
            if stop.is_set():
                return
            metrics.clear()
            queue_metrics.clear()
            started, cpu = time.perf_counter(), time.process_time()
            counters = await run_workers(store, queue, concurrency=1, stop_event=stop,
                                         worker_id=f"benchmark-{index}", execute=execute)
            report = {"counters": counters, "store_operations": metrics, "queue_operations": queue_metrics,
                      "worker_wall_seconds": time.perf_counter() - started,
                      "worker_process_cpu_seconds": time.process_time() - cpu}
            (directory / f"worker-{index}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    finally:
        await queue.close()


if __name__ == "__main__":
    asyncio.run(main())
