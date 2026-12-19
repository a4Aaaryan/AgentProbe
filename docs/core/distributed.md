# Distributed queue, storage and recovery

The Stage 7A architecture is preserved. Stage 7B adds leases, recovery, bounded
infrastructure retries and transactional schema migration. Native and all nine
CI jobs passed at `50c0afb96cfd71537dec589cdf1bcae3ad16061a` in
[CI 50486297411](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50486297411).
Repeated offline scalability measurements are reported separately in
[scalability.md](scalability.md); the measured implementation at
`42001773d666b6ed998487aaed85f19123e3d520` also passed all nine jobs in
[CI 50488251333](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50488251333).
No Kubernetes deployment or paid distributed execution.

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
stops taking new ones. A hard kill is recovered after PostgreSQL lease expiry.
Idle exit is a convenience, not a promise to wait through all future retry times;
keep at least one worker running until batch status reports `finished`.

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

## Lease, retry and reconciliation semantics (Stage 7B)

Schema version 2 upgrades the deployed version 1 transactionally under the
initialization advisory lock. Completed records remain intact; old running tasks
receive expired leases and can be recovered. Run `distributed init` on an existing
database; do not delete volumes. Future unknown schema versions fail closed.
Back up the database and stop old Stage 7A workers before upgrading: those old
binaries do not understand leases or fencing. Rolling mixed-version operation is
unsupported.

Task ownership is acquired under a PostgreSQL row lock, with an increasing
generation and fresh attempt UUID. `clock_timestamp()` on the server controls
lease validity and retry eligibility. Heartbeat renewal matches owner, generation
and UUID and cannot revive an expired lease. Result insertion locks the same task
row and verifies live ownership before insertion; a competing recovery/claim
cannot cross that locked ownership transition. No worker can replace a committed
logical result. Lease loss cancels cooperative execution; fencing still protects
storage if cancellation is delayed. Trusted blocking Python can delay heartbeats.

Redis XAUTOCLAIM recovers pending entries. A healthy PostgreSQL lease remains
authoritative even when Redis transfers a delivery. Completed/exhausted duplicate
messages are acknowledged without another attempt, including commit-before-ACK
crashes. A bounded periodic PostgreSQL scan expires abandoned attempts and
republishes eligible pending tasks whose publication is missing or old. This
also recovers published deliveries lost by Redis, and recreates missing consumer
groups. Healthy running attempts are excluded. Concurrent reconcilers use row
locks and SKIP LOCKED; the outbox's timestamp limits republication frequency.
Publication/commit ambiguity may still produce duplicate deliveries.

Only terminal task messages are acknowledged/deleted during bounded stream
cleanup. Neither age nor stream length permits deletion of unresolved work.
This namespace stream belongs to one AgentProbe consumer group; adding independent
groups is unsupported. No automatic completed PostgreSQL record retention policy
is imposed. Cleanup retains task/result/attempt diagnostics in PostgreSQL.

Attempt exhaustion is explicit (`exhausted`); batch `finished` includes completed
and exhausted logical tasks. `committed_results` counts final execution records,
not exhausted infrastructure tasks. Agent errors, timeouts, budgets and incorrect
behaviour are final agent outcomes, never reasons for infrastructure retries.
Engine infrastructure failures preserve their RunRecord as attempt evidence;
unexpected execution exceptions preserve their type. A hard-killed process loses
in-memory traces, while its attempt identity and expiry diagnosis survive.
Retries use bounded exponential backoff. Dependency calls have separate bounded
retries; persistent service failure exits the worker, leaving durable unfinished
work for a restarted/other worker. No infinite hidden dependency retry loop.

Environment settings use `AGENTPROBE_DIST_` plus these uppercase names:

| Setting | Default |
| --- | --- |
| LEASE_SECONDS / HEARTBEAT_SECONDS | 30 / 8 |
| MAX_ATTEMPTS | 3, persisted on first ownership acquisition |
| RETRY_BASE_SECONDS / RETRY_CAP_SECONDS | 1 / 30 |
| RECONCILE_SECONDS / REPUBLISH_SECONDS | 5 / 30 |
| PENDING_IDLE_MS | 1000 |
| SERVICE_RETRIES | 3 |

Heartbeat must be less than half the lease. Configure the same policy on all
workers; Compose passes the settings through with the defaults above. SIGTERM
drains current execution with heartbeat renewal; the stop grace must cover case
timeout and persistence. Hard kills rely on lease recovery. At-least-once execution
can repeat private environment work; unique committed results do not establish
exactly-once execution or external effects. Paid distribution remains disabled.

Recovery tests use actual child-process kills after claim, during private SQLite
execution and after PostgreSQL commit before Redis ACK. Other real-service tests
cover heartbeat retention, stale commits/renewals, concurrent recovery, duplicate
pending delivery, total stream loss, network interruption of authenticated Redis
and PostgreSQL, bounded retries, exhaustion, terminal-only cleanup, upgrading a
populated Stage 7A schema and graceful drain. Native test runs skip these tests.

References: [Redis consumer groups](https://redis.io/docs/latest/commands/xreadgroup/),
[pending recovery](https://redis.io/docs/latest/commands/xautoclaim/),
[acknowledgements](https://redis.io/docs/latest/commands/xack/),
[PostgreSQL row locking](https://www.postgresql.org/docs/16/sql-select.html)
and [Psycopg asynchronous connections](https://www.psycopg.org/psycopg3/docs/advanced/async.html).
