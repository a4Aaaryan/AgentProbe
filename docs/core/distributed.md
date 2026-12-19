# Distributed queue and storage: Stage 7A

This milestone is the offline submission/execution/storage path. Automated
abandoned-task recovery, expiring leases, bounded execution retries, outage
handling and the full stale-worker/termination test matrix are Stage 7B. Do not
use this milestone as a fault-tolerant production scheduler. No scalability
benchmark or Kubernetes deployment is claimed. No paid distributed execution.

## Identity and storage

A logical task ID is SHA-256 of the versioned canonical identity containing:
batch_id, case_id, agent_config_id, complete base-configuration fingerprint and
repetition_index. The base configuration includes the ordered dataset fingerprint.
A new intentional batch must have a new batch_id, even for identical cases and
configuration. A repeated submission of the same batch/specification is idempotent;
reusing its batch_id for different data/configuration/namespace is rejected.
Omitting --batch-id creates and prints a fresh UUID before service IO begins.

Execution attempts have separate UUIDs. An attempt UUID is also its RunRecord
run_id. Repetition r uses base seed + r, without implying deterministic hosted
responses. Existing metadata fields carry batch/logical task/configuration,
repetition, attempt, generation, worker and provenance identifiers. Frozen v1
contracts are unchanged.

PostgreSQL is authoritative for complete task payloads, batch metadata, attempts
and results. Database constraints enforce one result per logical task and unique
attempt/run IDs. Row locks and generation/owner checks gate result commits.
Committed result bodies are inserted once; the worker has no overwrite path.
Each attempt creates its own private SQLite retail environment. Local RunStore
is preserved and is never used for shared worker results.

Redis Streams carries only stable task references, not cases or grading rules.
Submission commits tasks and an outbox in PostgreSQL before publishing. Publishers
lock outbox rows with SKIP LOCKED. A Redis success followed by a lost PostgreSQL
commit can cause duplicate publication; workers must tolerate duplicate delivery.
An interrupted publisher can resume with `distributed publish` or repeat the
same explicit submission. Do not delete or truncate streams containing pending work.

Normal-path acknowledgement happens after the PostgreSQL result transaction
commits with synchronous_commit enabled. Delivery is at least once; execution
is not exactly once. PostgreSQL logical-result uniqueness is different from
exactly-once external effects. The only distributed adapter in Stage 7A is the
offline reference agent. Provider-backed/paid configurations are rejected before
submission and revalidated before execution. LocalGovernor and native live
execution remain available independently.

## Native commands and configuration

Install optional drivers with `python -m pip install -e ".[distributed]"`.
Use Python 3.11+; the command runner selects an event loop compatible with Psycopg
on Windows. Real service tests are run on Linux containers. Core native execution
does not import or need these drivers.

Configure secrets through environment or password files, not command arguments:

| Variable | Default / purpose |
| --- | --- |
| AGENTPROBE_POSTGRES_HOST / PORT | localhost / 5432 |
| AGENTPROBE_POSTGRES_USER / DB | agentprobe / agentprobe |
| AGENTPROBE_POSTGRES_PASSWORD_FILE | Read password from a private file |
| AGENTPROBE_POSTGRES_PASSWORD | Alternative environment credential |
| AGENTPROBE_POSTGRES_DSN | Optional full DSN override; keep private |
| AGENTPROBE_REDIS_HOST / PORT | localhost / 6379 |
| AGENTPROBE_REDIS_PASSWORD_FILE | Read password from a private file |
| AGENTPROBE_REDIS_PASSWORD | Alternative environment credential |
| AGENTPROBE_REDIS_URL | Optional redis:// or rediss:// override; keep private |
| AGENTPROBE_QUEUE_NAMESPACE | local; 1–64 letters/digits/underscore/hyphen |

Error summaries omit connection strings, passwords and case payloads. Store both
cases and records as evaluator-private. No external/Marico agent integration is
implemented; configurable trace redaction and synthetic-data privacy checks must
precede that future integration.

Assuming authenticated services are reachable (Compose publishes no host ports
by default, so its in-network commands below are usually easier):

```text
agentprobe distributed init
agentprobe distributed submit --dataset examples/retail_agent/smoke.json --batch-id demo-001 --repeats 4 --seed 41
agentprobe distributed worker --concurrency 2
```

Run another worker in an independent process/terminal. Workers normally wait for
new work. `--idle-exit 2` exits after an empty polling interval of at least two
seconds, useful for controlled demos. Ctrl+C/SIGTERM drains active deliveries and
stops taking new ones; a hard kill still requires the Stage 7B recovery work.

```text
agentprobe distributed status --batch-id demo-001
agentprobe distributed export --batch-id demo-001 --output runs/distributed/demo-001.jsonl
agentprobe validate-runs runs/distributed/demo-001.jsonl
agentprobe distributed publish --limit 1000
```

`submit --agent-config PATH` accepts an offline RunConfig; `--seed` overrides its
base seed when supplied. A consumer is created per concurrency slot. Status
reports logical task states, committed result count, attempt count and unpublished
outbox rows. `completed` is a committed execution record, not a successful grade;
the RunRecord's execution_status may report an execution failure.

## Docker workflow

The distributed image is a separate target. The default runtime/native image
still excludes the service drivers. Compose's `distributed` profile supplies
Redis, PostgreSQL and scalable independent worker containers, with password
files mounted as secrets and service readiness dependencies. Workers run as
UID 10001, with resource bounds and isolated environments.

```text
python docker/create_local_secret.py
docker compose -f docker/compose.yaml --profile distributed build worker
docker compose -f docker/compose.yaml --profile distributed up -d --wait redis postgres
docker compose -f docker/compose.yaml --profile distributed run --rm worker distributed init
docker compose -f docker/compose.yaml --profile distributed run --rm worker distributed submit --dataset /app/examples/retail_agent/smoke.json --batch-id demo-001 --repeats 4 --seed 41
docker compose -f docker/compose.yaml --profile distributed up -d --scale worker=2 worker
docker compose -f docker/compose.yaml --profile distributed run --rm --no-deps worker distributed status --batch-id demo-001
docker compose -f docker/compose.yaml --profile distributed run --rm --no-deps worker distributed export --batch-id demo-001 --output /results/demo-001.jsonl
docker compose -f docker/compose.yaml --profile distributed run --rm --no-deps worker validate-runs /results/demo-001.jsonl
docker compose -f docker/compose.yaml --profile distributed down
```

The named distributed-exports volume is separate from standalone results. Exports
are explicit snapshots of committed records; exporting before completion yields
partial output, so check status first. A server-side cursor streams records into
an atomic JSONL export. No file is regenerated after each distributed result.
Use one export writer per destination file. Native one-process SQLite/JSONL
behavior is unchanged.

Worker defaults: one concurrency slot, one CPU and 512 MB per replica. Configure
AGENTPROBE_WORKER_CONCURRENCY, AGENTPROBE_WORKER_CPUS, AGENTPROBE_WORKER_MEMORY,
AGENTPROBE_QUEUE_NAMESPACE and AGENTPROBE_STOP_GRACE. Keep stop grace longer than
the configured case timeout plus persistence overhead. More replicas require
more database connections; connections are currently short-lived, not pooled.

## Verification and current recovery boundaries

Run actual acceptance with Docker/Compose available:

```text
python docker/verify.py
python docker/verify_distributed.py
```

The first checks the existing native engine image plus authenticated supporting
services and persistence. The second builds the distributed targets, runs the
real PostgreSQL/Redis integration suite, submits the same explicit batch twice,
starts two independent worker containers, waits for twelve unique logical results
and twelve attempts, then exports/validates the records. It copies actual JSONL
and status counts into ignored runs/ for CI artifact upload. It measures no speedup.
Local Docker is unavailable; the recorded CI result establishes real execution.

[CI run 50475982882](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50475982882)
at `c538281f3d5d8598652dfa172db26f26e98af485` passed all nine jobs, including
the real distributed integration/independent-worker acceptance step. Artifact
`distributed-execution-evidence` contains the actual exported JSONL/status counts.
Logs show 11 distributed-suite tests passed. The archive hash and twelve records
were also validated locally; two distinct workers executed them. A selected
actual [distributed RunRecord](examples/distributed-run.json) is committed for
grader compatibility, using smoke-two-orders from the core smoke fixtures.

Integration coverage includes idempotent batch submission/conflict rejection,
durable outbox after failed publication, concurrent workers, duplicate messages,
isolated write environments, immutable committed results, distinct intentional
batches and on-demand exports. Core offline tests skip service integration unless
AGENTPROBE_INTEGRATION=1. Do not enable this against production infrastructure.

Stage 7A does **not** reclaim Redis pending entries or running PostgreSQL tasks
after crashes. A duplicate observed while another attempt runs is left pending;
a later delivery after completion can be acknowledged without executing again.
There are no expiring leases, automatic execution retry policy or outage retry
loops yet. An error leaves unfinished work durable/unacknowledged and exits the
worker. Do not manually overwrite results or label this recovery-complete.
Stage 7B must add/test reconciliation, lease expiry and fencing, retry exhaustion,
post-commit/pre-ACK termination, concurrent recovery and dependency outages before
Stage 7C benchmarks or Stage 8 deployment. Paid distributed execution stays disabled.

References: [Redis consumer groups](https://redis.io/docs/latest/commands/xreadgroup/),
[acknowledgements](https://redis.io/docs/latest/commands/xack/),
[PostgreSQL row locking](https://www.postgresql.org/docs/16/sql-select.html)
and [Psycopg asynchronous connections](https://www.psycopg.org/psycopg3/docs/advanced/async.html).
