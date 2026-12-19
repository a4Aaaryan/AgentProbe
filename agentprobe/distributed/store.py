"""PostgreSQL logical tasks/results, immutable result commits and durable outbox."""

import os
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from agentprobe.contracts import RunRecord
from agentprobe.provenance import fingerprint
from agentprobe.operational import event

from .models import TaskSpec
from .migrations import migrate
from .recovery import RecoveryPolicy
from .errors import BatchConflict, BatchNotFound

SCHEMA = """
CREATE TABLE IF NOT EXISTS agentprobe_dist_schema (version INT PRIMARY KEY CHECK (version=1));
INSERT INTO agentprobe_dist_schema VALUES (1) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS agentprobe_batches (
 batch_id TEXT PRIMARY KEY, namespace TEXT NOT NULL, manifest_fingerprint TEXT NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp());
CREATE TABLE IF NOT EXISTS agentprobe_tasks (
 task_id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES agentprobe_batches ON DELETE CASCADE,
 case_id TEXT NOT NULL, agent_config_id TEXT NOT NULL, configuration_fingerprint TEXT NOT NULL,
 repetition_index INT NOT NULL CHECK (repetition_index>=0), payload JSONB NOT NULL,
 state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','running','completed')),
 generation BIGINT NOT NULL DEFAULT 0 CHECK (generation>=0), owner TEXT,
 active_attempt_id UUID, updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(batch_id, case_id, agent_config_id, configuration_fingerprint, repetition_index));
CREATE TABLE IF NOT EXISTS agentprobe_attempts (
 attempt_id UUID PRIMARY KEY, task_id TEXT NOT NULL REFERENCES agentprobe_tasks ON DELETE CASCADE,
 generation BIGINT NOT NULL, worker_id TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'running',
 started_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(), finished_at TIMESTAMPTZ,
 UNIQUE(task_id, generation));
CREATE TABLE IF NOT EXISTS agentprobe_results (
 task_id TEXT PRIMARY KEY REFERENCES agentprobe_tasks ON DELETE CASCADE,
 attempt_id UUID NOT NULL UNIQUE REFERENCES agentprobe_attempts, run_id TEXT NOT NULL UNIQUE,
 body JSONB NOT NULL, committed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp());
CREATE TABLE IF NOT EXISTS agentprobe_outbox (
 task_id TEXT PRIMARY KEY REFERENCES agentprobe_tasks ON DELETE CASCADE,
 published_at TIMESTAMPTZ, redis_message_id TEXT);
CREATE INDEX IF NOT EXISTS agentprobe_tasks_batch_idx ON agentprobe_tasks(batch_id, state);
"""


@dataclass(frozen=True)
class Claim:
    task: TaskSpec
    attempt_id: str
    generation: int
    worker_id: str


class PostgresStore:
    def __init__(self, dsn, *, policy=None, **parameters):
        self._dsn, self._parameters = dsn, parameters
        self.policy = policy or RecoveryPolicy()

    async def connect(self):
        return await psycopg.AsyncConnection.connect(
            self._dsn, **self._parameters, connect_timeout=5, row_factory=dict_row,
            options="-c statement_timeout=15000 -c lock_timeout=5000 -c synchronous_commit=on")

    async def initialize(self):
        async with await self.connect() as connection:
            await migrate(connection, SCHEMA)

    async def submit(self, tasks, namespace):
        if not tasks or len({t.batch_id for t in tasks}) != 1 or len({t.task_id for t in tasks}) != len(tasks):
            raise ValueError("a submission must contain one nonempty unique logical batch")
        batch_id = tasks[0].batch_id
        manifest = fingerprint(sorted([t.model_dump(mode="json") for t in tasks], key=lambda t: t["task_id"]))
        async with await self.connect() as connection:
            await connection.execute("INSERT INTO agentprobe_batches(batch_id,namespace,manifest_fingerprint) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                                     (batch_id, namespace, manifest))
            batch = await (await connection.execute("SELECT * FROM agentprobe_batches WHERE batch_id=%s FOR UPDATE", (batch_id,))).fetchone()
            if batch["namespace"] != namespace or batch["manifest_fingerprint"] != manifest:
                raise BatchConflict("batch_id already belongs to a different submission; use a new batch_id")
            for task in tasks:
                await connection.execute("""INSERT INTO agentprobe_tasks(task_id,batch_id,case_id,agent_config_id,
                    configuration_fingerprint,repetition_index,payload) VALUES (%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT DO NOTHING""", (task.task_id, batch_id, task.case.case_id,
                    task.base_config.agent_config_id, task.configuration_fingerprint,
                    task.repetition_index, Jsonb(task.model_dump(mode="json"))))
                await connection.execute("INSERT INTO agentprobe_outbox(task_id) VALUES (%s) ON CONFLICT DO NOTHING", (task.task_id,))
        event("batch_submitted", batch_id=batch_id, logical_tasks=len(tasks))
        return batch_id

    async def publish_pending(self, queue, *, batch_id=None, limit=None):
        count = 0
        while limit is None or count < limit:
            async with await self.connect() as connection:
                row = await (await connection.execute("""SELECT o.task_id FROM agentprobe_outbox o
                    JOIN agentprobe_tasks t USING(task_id) JOIN agentprobe_batches b USING(batch_id)
                    WHERE o.published_at IS NULL AND t.state='pending' AND t.retry_at<=clock_timestamp()
                    AND b.namespace=%s AND (%s::text IS NULL OR b.batch_id=%s)
                    ORDER BY o.task_id LIMIT 1 FOR UPDATE OF o SKIP LOCKED""", (queue.namespace, batch_id, batch_id))).fetchone()
                if row is None:
                    return count
                message_id = await queue.publish(row["task_id"])
                # If Redis succeeds but this commit fails, publication may repeat.
                # Consumers never rely on unique delivery for result correctness.
                await connection.execute("UPDATE agentprobe_outbox SET published_at=clock_timestamp(),redis_message_id=%s WHERE task_id=%s",
                                         (message_id, row["task_id"]))
            event("task_published", batch_id=batch_id, logical_task_id=row["task_id"])
            count += 1
        return count

    async def claim(self, task_id, worker_id, namespace):
        async with await self.connect() as connection:
            row = await (await connection.execute("""SELECT t.* FROM agentprobe_tasks t
                JOIN agentprobe_batches b USING(batch_id) WHERE t.task_id=%s AND b.namespace=%s
                FOR UPDATE OF t""", (task_id, namespace))).fetchone()
            if row is None:
                raise ValueError("unknown logical task in this namespace")
            if row["state"] in ("completed", "exhausted"):
                return row["state"], None
            if row["state"] == "running":
                valid = await (await connection.execute("SELECT %s::timestamptz > clock_timestamp() AS valid", (row["lease_until"],))).fetchone()
                if not valid["valid"]:
                    await self._expire(connection, row)
                    return "busy", None
            if row["state"] != "pending":
                return "busy", None
            ready = await (await connection.execute("SELECT %s::timestamptz <= clock_timestamp() AS ready", (row["retry_at"],))).fetchone()
            if not ready["ready"]:
                return "busy", None
            task = TaskSpec.model_validate(row["payload"])
            attempt_id, generation = str(uuid.uuid4()), row["generation"] + 1
            await connection.execute("""UPDATE agentprobe_tasks SET state='running',owner=%s,
                active_attempt_id=%s,generation=%s,updated_at=clock_timestamp(),
                lease_until=clock_timestamp()+(%s * interval '1 second'),
                max_attempts=COALESCE(max_attempts,%s) WHERE task_id=%s""",
                (worker_id, attempt_id, generation, self.policy.lease_seconds, self.policy.max_attempts, task_id))
            await connection.execute("INSERT INTO agentprobe_attempts(attempt_id,task_id,generation,worker_id) VALUES (%s,%s,%s,%s)",
                                     (attempt_id, task_id, generation, worker_id))
            claim = Claim(task, attempt_id, generation, worker_id)
        event("task_acquired", batch_id=task.batch_id, logical_task_id=task_id, attempt_id=attempt_id,
              worker_id=worker_id, generation=generation)
        return "claimed", claim

    async def complete(self, claim, run: RunRecord):
        task = claim.task
        if (run.run_id != claim.attempt_id or run.case_id != task.case.case_id
                or run.agent_config_id != task.base_config.agent_config_id
                or run.dataset_version != task.case.dataset_version
                or run.repetition_index != task.repetition_index
                or run.seed != task.base_config.seed + task.repetition_index):
            raise ValueError("RunRecord does not belong to the claimed logical task")
        async with await self.connect() as connection:
            row = await (await connection.execute("SELECT * FROM agentprobe_tasks WHERE task_id=%s FOR UPDATE", (task.task_id,))).fetchone()
            if not await self._owns(connection, row, claim):
                return False
            result = await connection.execute("""INSERT INTO agentprobe_results(task_id,attempt_id,run_id,body)
                VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (task.task_id, claim.attempt_id, run.run_id, Jsonb(run.model_dump(mode="json"))))
            if result.rowcount != 1:
                return False
            await connection.execute("UPDATE agentprobe_tasks SET state='completed',lease_until=NULL,updated_at=clock_timestamp() WHERE task_id=%s", (task.task_id,))
            await connection.execute("UPDATE agentprobe_attempts SET state='completed',finished_at=clock_timestamp() WHERE attempt_id=%s", (claim.attempt_id,))
        event("result_persisted", batch_id=task.batch_id, logical_task_id=task.task_id,
              attempt_id=claim.attempt_id, worker_id=claim.worker_id, execution_status=run.execution_status)
        return True

    async def _owns(self, connection, row, claim):
        if (row is None or row["state"] != "running" or row["owner"] != claim.worker_id
                or row["generation"] != claim.generation or str(row["active_attempt_id"]) != claim.attempt_id):
            return False
        return (await (await connection.execute("SELECT %s::timestamptz > clock_timestamp() AS valid", (row["lease_until"],))).fetchone())["valid"]

    async def renew(self, claim):
        async with await self.connect() as connection:
            result = await connection.execute("""UPDATE agentprobe_tasks SET
                lease_until=clock_timestamp()+(%s * interval '1 second'),updated_at=clock_timestamp()
                WHERE task_id=%s AND state='running' AND owner=%s AND generation=%s
                AND active_attempt_id=%s AND lease_until>clock_timestamp()""",
                (self.policy.lease_seconds, claim.task.task_id, claim.worker_id, claim.generation, claim.attempt_id))
            return result.rowcount == 1

    async def _expire(self, connection, row, *, code="lease_expired", evidence=None):
        exhausted = row["generation"] >= (row["max_attempts"] or self.policy.max_attempts)
        await connection.execute("""UPDATE agentprobe_attempts SET state=%s,finished_at=clock_timestamp(),
            diagnostics=%s,evidence=%s WHERE attempt_id=%s""",
            ("abandoned" if code == "lease_expired" else "infrastructure_failed",
             Jsonb({"code": code}), Jsonb(evidence) if evidence is not None else None, row["active_attempt_id"]))
        await connection.execute("""UPDATE agentprobe_tasks SET state=%s,owner=NULL,active_attempt_id=NULL,
            lease_until=NULL,retry_at=clock_timestamp()+(%s * interval '1 second'),
            updated_at=clock_timestamp() WHERE task_id=%s""",
            ("exhausted" if exhausted else "pending", self.policy.backoff(row["generation"]), row["task_id"]))
        # Reset the outbox only for retryable work; terminal deliveries may be ACKed.
        if not exhausted:
            await connection.execute("UPDATE agentprobe_outbox SET published_at=NULL WHERE task_id=%s", (row["task_id"],))
        fields = {"batch_id": row["batch_id"], "logical_task_id": row["task_id"],
                  "attempt_id": str(row["active_attempt_id"]), "worker_id": row["owner"],
                  "generation": row["generation"], "error_classification": code}
        if code == "lease_expired":
            event("lease_expired", **fields)
        event("task_exhausted" if exhausted else "task_retry_scheduled", **fields)
        return exhausted

    async def fail(self, claim, *, code, evidence=None):
        """Record infrastructure failure only while the attempt still owns a live lease."""
        async with await self.connect() as connection:
            row = await (await connection.execute("SELECT * FROM agentprobe_tasks WHERE task_id=%s FOR UPDATE", (claim.task.task_id,))).fetchone()
            if not await self._owns(connection, row, claim):
                return False
            await self._expire(connection, row, code=code, evidence=evidence)
            return True

    async def recover_expired(self, namespace, limit=100):
        async with await self.connect() as connection:
            rows = await (await connection.execute("""SELECT t.* FROM agentprobe_tasks t
                JOIN agentprobe_batches b USING(batch_id) WHERE b.namespace=%s AND state='running'
                AND lease_until<=clock_timestamp() ORDER BY lease_until LIMIT %s FOR UPDATE OF t SKIP LOCKED""",
                (namespace, limit))).fetchall()
            for row in rows:
                await self._expire(connection, row)
                event("task_recovered", batch_id=row["batch_id"], logical_task_id=row["task_id"],
                      attempt_id=str(row["active_attempt_id"]), worker_id=row["owner"], error_classification="lease_expired")
            return len(rows)

    async def reconcile(self, queue, limit=100):
        """Bounded republication even if a previously published Redis message vanished."""
        recovered = await self.recover_expired(queue.namespace, limit)
        count = 0
        # Lock tasks before outbox rows, matching expiry/failure lock order.
        async with await self.connect() as connection:
            rows = await (await connection.execute("""SELECT t.task_id FROM agentprobe_tasks t
                JOIN agentprobe_batches b USING(batch_id) JOIN agentprobe_outbox o USING(task_id)
                WHERE b.namespace=%s AND t.state='pending' AND t.retry_at<=clock_timestamp()
                AND (o.published_at IS NULL OR o.published_at<=clock_timestamp()-(%s * interval '1 second'))
                ORDER BY o.published_at NULLS FIRST LIMIT %s FOR UPDATE OF t,o SKIP LOCKED""",
                (queue.namespace, self.policy.republish_seconds, limit))).fetchall()
            for row in rows:
                message_id = await queue.publish(row["task_id"])
                await connection.execute("UPDATE agentprobe_outbox SET published_at=clock_timestamp(),redis_message_id=%s WHERE task_id=%s", (message_id, row["task_id"]))
                count += 1
                event("task_published", logical_task_id=row["task_id"])
        return {"recovered": recovered, "republished": count}

    async def terminal_ids(self, namespace, task_ids):
        if not task_ids:
            return set()
        async with await self.connect() as connection:
            rows = await (await connection.execute("""SELECT t.task_id FROM agentprobe_tasks t
                JOIN agentprobe_batches b USING(batch_id) WHERE b.namespace=%s
                AND t.task_id=ANY(%s) AND t.state IN ('completed','exhausted')""", (namespace, list(task_ids)))).fetchall()
            return {row["task_id"] for row in rows}

    async def status(self, batch_id, *, namespace=None):
        async with await self.connect() as connection:
            if not await (await connection.execute("""SELECT batch_id FROM agentprobe_batches
                WHERE batch_id=%s AND (%s::text IS NULL OR namespace=%s)""", (batch_id, namespace, namespace))).fetchone():
                raise BatchNotFound("unknown batch_id")
            states = await (await connection.execute("SELECT state,COUNT(*)::int AS count FROM agentprobe_tasks WHERE batch_id=%s GROUP BY state", (batch_id,))).fetchall()
            attempts = await (await connection.execute("SELECT COUNT(*)::int AS count FROM agentprobe_attempts a JOIN agentprobe_tasks t USING(task_id) WHERE t.batch_id=%s", (batch_id,))).fetchone()
            published = await (await connection.execute("SELECT COUNT(*)::int AS count FROM agentprobe_outbox o JOIN agentprobe_tasks t USING(task_id) WHERE t.batch_id=%s AND o.published_at IS NULL", (batch_id,))).fetchone()
            results = await (await connection.execute("SELECT COUNT(*)::int AS count FROM agentprobe_results r JOIN agentprobe_tasks t USING(task_id) WHERE t.batch_id=%s", (batch_id,))).fetchone()
            failures = await (await connection.execute("""SELECT COUNT(*)::int AS count FROM agentprobe_attempts a
                JOIN agentprobe_tasks t USING(task_id) WHERE t.batch_id=%s AND a.state IN ('abandoned','infrastructure_failed')""", (batch_id,))).fetchone()
        terminal = sum(r["count"] for r in states if r["state"] in ("completed", "exhausted"))
        return {"batch_id": batch_id, "states": {r["state"]: r["count"] for r in states},
                "total_tasks": sum(r["count"] for r in states), "execution_attempts": attempts["count"],
                "terminal_tasks": terminal, "finished": terminal == sum(r["count"] for r in states),
                "infrastructure_failed_attempts": failures["count"],
                "committed_results": results["count"], "unpublished_tasks": published["count"]}

    async def results_page(self, batch_id, namespace, *, limit=10, after=None):
        """Bounded keyset page. While executing, refresh from the beginning for late results."""
        if not 1 <= limit <= 20:
            raise ValueError("invalid page size")
        await self.status(batch_id, namespace=namespace)
        async with await self.connect() as connection:
            rows = await (await connection.execute("""SELECT r.task_id,r.body FROM agentprobe_results r
                JOIN agentprobe_tasks t USING(task_id) WHERE t.batch_id=%s
                AND (%s::text IS NULL OR r.task_id>%s) ORDER BY r.task_id LIMIT %s""",
                (batch_id, after, after, limit + 1))).fetchall()
        more = len(rows) > limit
        page = rows[:limit]
        return [RunRecord.model_validate(row["body"]) for row in page], page[-1]["task_id"] if more else None

    async def export_jsonl(self, batch_id, destination):
        await self.status(batch_id)  # Unknown batches are not silently exported empty.
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary, count = None, 0
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=target.parent,
                                             prefix=".distributed-", suffix=".tmp", delete=False) as output:
                temporary = Path(output.name)
                async with await self.connect() as connection:
                    async with connection.cursor(name="run_export") as cursor:
                        await cursor.execute("""SELECT r.body FROM agentprobe_results r JOIN agentprobe_tasks t USING(task_id)
                            WHERE t.batch_id=%s ORDER BY t.case_id,t.repetition_index,t.task_id""", (batch_id,))
                        async for row in cursor:
                            output.write(RunRecord.model_validate(row["body"]).model_dump_json() + "\n")
                            count += 1
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, target)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
        return count
