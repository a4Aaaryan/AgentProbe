# Optional local execution API and operational logs

Stage 8.1 adds a small FastAPI interface over the existing PostgreSQL task store,
Redis outbox/queue and offline worker. It adds no scheduler, schema, pool,
authentication framework or frontend. Frozen evaluator contracts and the kind
worker deployment are unchanged. The implementation at
`ed326254c7cd1077101ec7b2bb4a1d96ee2b9502` passed all ten jobs in
[CI 50511321916](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50511321916),
including real HTTP/service execution, the existing distributed recovery suite
and actual kind acceptance. Local Docker is unavailable; this is remote Ubuntu
container/cluster evidence, not a local Windows Docker claim.

The API is for trusted local demonstrations. It has no authentication and returns
complete evaluator-private RunRecords. Bind to localhost, keep service credentials
private and do not expose it publicly. Paid/provider-backed distributed execution
is rejected. Execution completion is not a correctness grade; grading algorithms,
golden datasets and scientific agent evaluation remain future work.

## Startup

With authenticated Redis/PostgreSQL already reachable through the environment
settings in [distributed.md](distributed.md), install the optional API extra:

```powershell
.venv/Scripts/python -m pip install -e ".[api]"
.venv/Scripts/python -m agentprobe.api
```

Default address: `127.0.0.1:8000`. Swagger: <http://127.0.0.1:8000/docs>.
OpenAPI: <http://127.0.0.1:8000/openapi.json>. `--host` and `--port` are explicit
overrides. The entry point selects the Psycopg-compatible asyncio loop on Windows.
Start an existing worker in another terminal to execute accepted tasks:

```powershell
$env:AGENTPROBE_LOG_JSON = "1"
.venv/Scripts/agentprobe distributed worker --concurrency 1
```

The API starts even when dependencies are unavailable; `/health` then returns
503. PostgreSQL must be reachable to submit or retrieve a batch. The native
standalone engine does not require FastAPI, Uvicorn, Docker or these services.

For a self-contained Docker demonstration using the existing services:

```text
python docker/create_local_secret.py
docker compose -f docker/compose.yaml --profile distributed --profile api up -d --build redis postgres worker api
```

The separate optional `api` image target extends the distributed image with
hash-locked web dependencies. Workers keep their original lightweight image.
The container listens on `0.0.0.0` internally; Compose publishes it only on
`127.0.0.1:8000`. Set `AGENTPROBE_API_PORT` if that host port is in use. No API
Deployment, Ingress or Kubernetes Service is added; the proven kind manifests
are unchanged.

## Requests and responses

All four endpoints use typed Pydantic models. Submissions contain complete inline
EvaluationCases, never server-side file paths. The optional `config` is the frozen
RunConfig; it defaults to offline `reference-v1`. `batch_id` is required so the
caller can safely retry an ambiguous HTTP outcome with the same specification.

| Endpoint | Result |
| --- | --- |
| `POST /batches` | 202 durable accepted batch; identical submission is idempotent |
| `GET /batches/{batch_id}` | 200 authoritative workflow counts; unknown/other-namespace batch 404 |
| `GET /batches/{batch_id}/results?limit=2&cursor=...` | 200 partial or completed committed RunRecords |
| `GET /health` | 200 ready, or 503 with boolean dependency readiness |

Create a client-side JSON request from the existing core smoke fixtures:

```powershell
.venv/Scripts/python -c "import json,pathlib; p=pathlib.Path('runs/api-request.json'); p.parent.mkdir(exist_ok=True); p.write_text(json.dumps({'batch_id':'local-demo-001','cases':json.loads(pathlib.Path('examples/retail_agent/smoke.json').read_text()),'repetitions':2}))"
curl.exe -i -H "Content-Type: application/json" --data-binary "@runs/api-request.json" http://127.0.0.1:8000/batches
curl.exe http://127.0.0.1:8000/batches/local-demo-001
curl.exe "http://127.0.0.1:8000/batches/local-demo-001/results?limit=2"
curl.exe http://127.0.0.1:8000/health
```

On Linux use `curl` and `.venv/bin/python`. The file is read by the client and
sent as inline JSON; the server receives no filesystem path. A typical accepted
response is:

```json
{"batch_id":"local-demo-001","total_logical_tasks":6,"publication_pending":false,"published_messages":6}
```

The existing transactional outbox commits tasks before publication. If Redis
fails after that durable submission, the response remains **202** with
`publication_pending: true` and `published_messages: null`; the existing worker
reconciler publishes it after recovery. Null means the publication count is
unknown, since some publication may have happened before failure. No new API
background scheduler is involved. A duplicate accepted request may publish zero
messages, or pending outbox work; it never creates another logical batch.

Reuse a batch ID only for the identical cases/configuration/repetitions. A
different specification returns 409. Invalid inputs, paid/provider configurations,
duplicate case IDs or unsupported retail state return 422. Unavailable required
storage returns 503. Unexpected internal failures return a generic 500. Errors
omit input values, credentials, DSNs and exception text. `X-Request-ID` correlates
every HTTP response with its operational event.

Completed six-task workflow example:

```json
{"batch_id":"local-demo-001","state":"completed","total_logical_tasks":6,"pending":0,"running":0,"completed":6,"exhausted":0,"execution_attempts":6,"infrastructure_failures":0,"committed_results":6,"batch_complete":true}
```

PostgreSQL remains authoritative:

```mermaid
stateDiagram-v2
    Pending --> Running: acquire live lease
    Running --> Completed: commit final execution record
    Running --> Pending: infrastructure retry after backoff
    Running --> Exhausted: infrastructure retry limit
```

`completed` counts committed execution records, including genuine agent errors,
timeouts or budget failures. Inspect each RunRecord's `execution_status`; no API
field represents a successful evaluation grade. Infrastructure failures can retry;
incorrect agent behavior does not. A batch is complete when all tasks are
completed or exhausted; its top-level state is `completed_with_exhausted_tasks`
if any task exhausted its retry limit. At-least-once execution and unique committed
logical results retain their existing meanings.

## Bounds and pagination

- Maximum raw request body: **1 MiB**, checked before JSON parsing, including
  chunked requests. Each body read has a ten-second timeout.
- 1–50 cases, 1–20 integer repetitions, at most **200 logical tasks** per request.
  Batch IDs use 1–128 letters/digits/underscore/dot/hyphen, starting with a letter
  or digit. No arbitrary server-side paths or external agent code are accepted.
- Results default to ten records, with `limit` bounded to **1–20**. A cursor is
  a validated 64-character logical task ID. Pages read PostgreSQL directly;
  JSONL is not regenerated after each result. Responses contain whole RunRecords,
  so byte size depends on trace size; this is not a public large-payload service.
- `items` contains committed records, `next_cursor` indicates another currently
  available page, and `batch_complete` distinguishes partial from terminal work.
  Results are ordered by logical task ID. While workers are running, a late result
  may sort before a previous cursor. Refresh from the beginning after completion
  and deduplicate by `run_id`; pagination is not a live snapshot or event stream.
  Exhausted tasks have attempt diagnostics in PostgreSQL, not a fabricated final
  RunRecord in this endpoint.

## Structured operational logging

The API enables Python stdlib JSON logging to stdout. Existing CLI output remains
unchanged by default; set `AGENTPROBE_LOG_JSON=1` to add operational records for
distributed CLI commands. Compose workers enable this by default; use
`docker compose ... logs api worker`. Existing CLI messages/counters still appear
on stdout alongside those records. To opt in on an existing kind worker without
changing its architecture: `kubectl ... set env deployment/worker AGENTPROBE_LOG_JSON=1`.

Example format (illustrative identifiers):

```json
{"timestamp":"2026-12-19T16:00:00+00:00","level":"INFO","event":"result_persisted","batch_id":"local-demo-001","logical_task_id":"logical-id","attempt_id":"attempt-uuid","worker_id":"worker-1","execution_status":"completed"}
```

Events cover batch submission, task publication/acquisition, execution start/end,
durable result persistence, ACK, lease expiry/recovery, retry/exhaustion, worker
startup/shutdown and API request completion/failure. Applicable fields include
batch/task/attempt/worker IDs, generation, request ID, status, error classification
and duration. Request logs use route templates and omit URLs/query strings.
API request IDs correlate with batch IDs; workers use batch/task/attempt IDs rather
than carrying an HTTP request through Redis. Choose non-sensitive opaque batch IDs.

The formatter allowlists metadata and omits free-text messages, exception strings,
tracebacks, credentials, evaluation rules, prompts and tool payloads. It does not
log successful heartbeat or idle worker polling operations. API requests,
including progress polling, still receive request-completion events. Operational logs are best-effort diagnostics,
not a durable audit or task-state source; some retry/recovery observations occur
inside a transaction that could later roll back. PostgreSQL owns state. Existing
RunRecord traces remain separate and complete; log filtering is not trace
redaction. Trace privacy safeguards still precede future external-agent integration.

## Reproduction and verification

With Docker installed:

```text
python docker/verify.py
python docker/verify_distributed.py
python docker/verify_api.py
python deploy/verify_kind.py
```

The API verifier uses real localhost HTTP, authenticated Redis/PostgreSQL and an
existing worker. It verifies pending/running/partial/completed counts, pagination,
frozen RunRecord validation, duplicate/conflict/paid rejection, actual service
outages, durable deferred outbox recovery, structured event correlation and
absence of generated credentials/private-rule sentinels from logs. It writes
synthetic evidence under ignored `runs/agentprobe-api-.../` and stops its Compose
project. Focused tests use `python -m pytest -q tests/core/api tests/core/test_operational.py`
after installing `.[dev,api]`; base native tests skip the optional HTTP module when
web/service drivers are absent.

Actual results at the tested checkpoint:

| Check | Result |
| --- | --- |
| Native Windows with base/dev extras | 77 passed, 21 skipped (optional HTTP module, service tests, POSIX signal) |
| Local Windows with API extras | 95 passed, 20 skipped |
| Standard Linux container | 78 passed, 20 skipped |
| Real distributed/recovery suite | 26 passed |
| Focused API/log suite in API test image | 20 passed |
| Real HTTP experiment | 6 unique logical results / 6 attempts; observed pending, running, partial and complete |
| Duplicate/conflict/paid inputs | No extra logical tasks/results; HTTP 409/422 as required |
| Redis outage | 503 readiness; durable 202 deferred batch; 1 result/attempt after recovery |
| PostgreSQL outage | Sanitized 503 readiness/status; existing results retrievable after restart |
| Actual kind rerun | Scaling, exit-137 restart, forced active-work recovery, persistent export and graceful drain all passed |

There are no unresolved failing checks. The focused TestClient suite emits one
upstream Starlette/httpx deprecation warning; the actual Uvicorn HTTP experiment
passes independently of TestClient. No extra compatibility dependency was added
solely to silence that warning.

[Artifact 17319705003](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50511321916/artifacts/17319705003)
contains the actual API evidence, six full HTTP RunRecords and 152 structured
operational events. Its ZIP SHA-256 matched locally:
`b8f27dd08f9ad132283d981c903b8cbe44496bfd56c95933e851be1b94322dc7`.
All six records were independently validated, with unique logical/run IDs and
matching attempt IDs. The allowed log fields, each run's acquisition/execution/
persist/ACK events, request-to-batch correlation, partial progress and deferred
publication recovery were checked. Generated credentials and a private-rule
sentinel were absent from actual service logs during acceptance.

Committed [HTTP evidence](api-evidence.json), [actual operational events](api-operational.jsonl)
and [one real HTTP RunRecord](examples/api-run.json) remain available after artifact
expiry. API and operational logs are an infrastructure interface; evaluation
algorithms and datasets remain unimplemented. Architecture is frozen after 8.1,
and further implementation requires explicit user authorization.

Stop a manually started API demonstration with:

```text
docker compose -f docker/compose.yaml --profile distributed --profile api down
```

Named PostgreSQL/Redis volumes are retained; no `--volumes` deletion is requested.
No paid APIs, public exposure, frontend or evaluation algorithms are implemented.

References: [FastAPI error handlers](https://fastapi.tiangolo.com/tutorial/handling-errors/)
and [Swagger/OpenAPI](https://fastapi.tiangolo.com/tutorial/first-steps/).
