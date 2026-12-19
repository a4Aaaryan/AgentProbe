"""Real child process crash points; never installed as application functionality."""

import asyncio
import sys
from pathlib import Path

from agentprobe.adapters import ReferenceAgent
from agentprobe.distributed.settings import store_from_env, queue_from_env
from agentprobe.distributed.worker import execute_delivery
from agentprobe.engine.runner import _run_case


async def main():
    namespace, phase, marker_path = sys.argv[1:]
    store, queue = store_from_env(), queue_from_env()
    queue.namespace = namespace
    queue.stream = f"agentprobe:{namespace}:tasks"
    marker = Path(marker_path)

    async def pause():
        marker.write_text(phase, encoding="utf-8")
        await asyncio.Event().wait()

    original_claim, original_complete = store.claim, store.complete

    async def claim(*args):
        result = await original_claim(*args)
        if result[0] == "claimed" and phase == "claim":
            await pause()
        return result

    async def complete(*args):
        result = await original_complete(*args)
        if result and phase == "commit":
            await pause()
        return result

    class PausingAgent(ReferenceAgent):
        async def respond(self, context, call_tool):
            result = await super().respond(context, call_tool)
            await pause()  # Private SQLite work happened; RunRecord not yet committed.
            return result

    async def execute(case, adapter, config, **kwargs):
        return await _run_case(case, PausingAgent(), config, **kwargs)

    store.claim, store.complete = claim, complete
    delivery = await queue.receive("doomed", block_ms=100)
    if delivery is None:
        raise RuntimeError("child did not receive its task")
    try:
        await execute_delivery(store, queue, *delivery, "doomed", execute=execute if phase == "execution" else None)
    finally:
        await queue.close()


if __name__ == "__main__":
    asyncio.run(main())
