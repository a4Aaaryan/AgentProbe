"""Read-only acceptance evidence, executed through the existing CLI utility pod."""

import asyncio
import json
import sys

from agentprobe.distributed.settings import store_from_env
from agentprobe.provenance import fingerprint


async def main():
    store = store_from_env()
    batch_id = sys.argv[1]
    async with await store.connect() as connection:
        tasks = await (await connection.execute("""SELECT task_id,state,owner,generation,active_attempt_id,
            lease_until,lease_until>clock_timestamp() AS lease_active FROM agentprobe_tasks
            WHERE batch_id=%s ORDER BY task_id""", (batch_id,))).fetchall()
        attempts = await (await connection.execute("""SELECT a.attempt_id,a.task_id,a.generation,a.worker_id,
            a.state,a.started_at,a.finished_at,a.diagnostics FROM agentprobe_attempts a
            JOIN agentprobe_tasks t USING(task_id) WHERE t.batch_id=%s ORDER BY a.task_id,a.generation""", (batch_id,))).fetchall()
        rows = await (await connection.execute("""SELECT r.task_id,r.attempt_id,r.run_id,r.body
            FROM agentprobe_results r JOIN agentprobe_tasks t USING(task_id)
            WHERE t.batch_id=%s ORDER BY r.task_id""", (batch_id,))).fetchall()
    results = [{"task_id": row["task_id"], "attempt_id": str(row["attempt_id"]), "run_id": row["run_id"],
                "worker_id": row["body"]["metadata"]["distributed"]["worker_id"],
                "execution_status": row["body"]["execution_status"],
                "body_fingerprint": fingerprint(row["body"])} for row in rows]
    print(json.dumps({"status": await store.status(batch_id), "tasks": tasks, "attempts": attempts,
                      "results": results}, default=str, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(main())
