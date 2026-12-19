# AgentProbe core: work completed so far

Updated: 19 December 2026.

## Current status

Stage 8 passed independent review at `226c9b0`. The final infrastructure
milestone, Stage 8.1, is complete: an optional trusted-local REST API and safe
operational JSON logs reuse the distributed architecture. All ten CI jobs passed,
including real HTTP/service execution and actual kind acceptance. Work is stopped
for project understanding. Infrastructure architecture is frozen; further
implementation requires explicit user authorization. All work stays on `core`,
and development remains sequential.

The latest tested implementation commit is:

`ed326254c7cd1077101ec7b2bb4a1d96ee2b9502` (Stage 8.1)

Stage 8's final verified handoff remains
`226c9b07f2c9bb9c3292244bfe3e1311a60f5d5c`.

Stage 7B passed independently at `50c0afb96cfd71537dec589cdf1bcae3ad16061a`. See
[handoff.md](handoff.md) for exact commands, environment requirements, verification
evidence and next-account instructions.

Historical contract checkpoint (not the next account's development base):

`25a734deb3a9e2987fd01a99628d21739b758ff1`

All implementation work stayed on `core`. No merge into another branch was
performed. Account B's graders, datasets, analytics and dashboard implementation
were not modified.

## Implementation plan and package setup

[implementation_plan.md](../../implementation_plan.md) records the full staged
delivery plan, ownership boundaries, contract freeze, acceptance checks and
infrastructure requirements.

The project is an installable Python 3.11+ package using Pydantic v2, HTTPX and
Typer, with asyncio and SQLite in the execution infrastructure. Optional
dependency groups cover evaluation, dashboard, ML, development, distributed
services and the local API. Declaring an optional dependency does not mean its feature is already
implemented.

README installation instructions, `.gitignore` and `.env.example` are present.
The editable installation was validated during Stage 0 using Python 3.12.

## Stage 0: shared contracts

Implemented in [agentprobe/contracts.py](../../agentprobe/contracts.py):

- Versioned `EvaluationCase`, `TraceEvent`, `RunConfig`, `RunRecord`,
  `EvaluationResult` and `Violation` models.
- Typed declarative trajectory, state, memory, conversation-branch and fault
  definitions, including scope, predicates, dependencies, ordering and counts.
- Execution budgets, permissions, error information, token usage and pricing.
- Distinct completed, timed-out, budget-exhausted, agent-error, provider-error
  and infrastructure-error execution statuses.
- Nullable unknown usage and cost; missing information is not represented as zero.
- Validation for schema versions, unexpected fields, event ordering/run identity,
  mutation snapshots and inconsistent rules/results.

[shared-contract-v1.md](shared-contract-v1.md) documents serialization, enums,
nullability, event ordering, privacy boundaries, the `run_case`/`grade_run`
interface agreement and canonical retail state/tool semantics. Generated JSON
Schemas are under `docs/core/schemas/`.

Complete validated examples are available for [EvaluationCase](examples/case.json),
[RunRecord](examples/run.json), [EvaluationResult](examples/evaluation.json) and
[retail state](examples/state.json). The evaluation example is illustrative data;
Account A has not implemented a grader.

The shared contracts and interface document have not changed since Stage 0.
[contract-change-requests.md](contract-change-requests.md) contains no proposed changes.

## Stage 1: retail environment and adapters

Implemented a retail simulator in `agentprobe/environments/` with a private
SQLite database per environment, in memory by default. Canonical state is stored
as a JSON document inside a transactional SQLite table.

The eight tools are `get_inventory`, `get_product_price`,
`get_customer_preferences`, `get_discount_policy`, `place_order`, `cancel_order`,
`create_escalation` and `get_order_history`.

The simulator validates strict tool arguments, retailer/tool permissions,
inventory, currency and discount policy. Writes commit business state and
idempotency records together. Identical write retries return the saved result;
conflicting key reuse fails. Cancellation restores stock once. Prices and order
totals use integer minor currency units.

Implemented an abstract adapter interface plus reference, scripted, deliberately
defective and external-function adapters in `agentprobe/adapters/`. The normal
adapter interface exposes current/past observable messages and permitted tools,
without giving the adapter the EvaluationCase or database connection.

Details: [retail-execution.md](retail-execution.md).

## Stage 2: execution, tracing and persistence

Implemented `run_case` and a batch runner in `agentprobe/engine/` with bounded
asyncio concurrency, repetitions, fresh adapter instances for batches, reset
hooks, effective case/run budgets and wall-clock timeouts.

The recorder in `agentprobe/tracing/` assigns increasing event sequences and
correlates tool starts, committed mutations and completions using invocation IDs.
Retries receive separate invocation IDs and attempt numbers. An injectable clock
supports deterministic timing tests. Failed executions retain partial traces and
available final state.

RunRecords contain configuration, seed, dataset version, state snapshots, public
events, final response, execution status, latency and available usage/cost.
`RunStore` in `agentprobe/storage/` stores complete records in SQLite and exports
replayable JSONL. SQLite is the source of truth; JSONL can be regenerated.

## Stage 3: chaos and multi-turn execution

Implemented deterministic schedules and seeded probabilistic fault selection in
`agentprobe/chaos/`, covering HTTP 500, HTTP 429, connection timeout, delay,
malformed JSON, temporary unavailability and a successful dispatch followed by a
lost response. A mock HTTP transport supports local fault tests.

Post-commit lost-response tests verify that the mutation is recorded before the
failed response and that a retry with the same key does not create another order.
Pre-dispatch faults leave state unchanged.

Conversations support up to 20 turns, multiple operations and restricted
JSON-path conditions selecting the current user message. Future messages and
branch alternatives are not exposed through the adapter context. Previous
constraints are not automatically repeated to the agent.

## Stage 4: live provider adapter and local spending controls

Implemented an HTTPX adapter for the OpenAI-compatible Chat Completions protocol,
with structured tool definitions, dispatch, multi-turn history, request timeouts,
provider-error classification, token usage and estimated cost.

Basic, improved and safeguarded configurations vary the system prompt while
using the same environment rules. Live execution requires explicit opt-in,
credentials, pricing and a spending limit. Credentials remain outside RunConfig.
Provider reasoning fields are excluded from the stored conversation and traces.

`LocalGovernor` reserves request cost and token allowances before dispatch. Its
lock protects concurrent reservations within one process. Unknown charges and
failed/cancelled requests retain their reservation. A shared governor can enforce
a local batch-wide allowance; cross-process coordination is still pending.

All provider tests use mock HTTP. No live paid calls or paid experiments have
been run. Compatibility and estimate assumptions are documented in
[live-providers.md](live-providers.md).

## Commits and validation

Each implemented stage was committed and pushed independently.

| Stage | Commit SHA | Offline tests at completion |
| --- | --- | --- |
| 0: contracts and plan | `25a734deb3a9e2987fd01a99628d21739b758ff1` | 13 passed |
| 1: retail and adapters | `6f364cca2494ceb7c5b7b465e56f5441b588d56d` | 19 passed |
| 2: execution and tracing | `2f744fcb21db890632e9be0a6e779a571d8881ee` | 25 passed |
| 3: chaos and conversations | `8ac7b7f5be58c4eb96538ab6f6b573fd8c2c4955` | 35 passed |
| 4: live adapter and limits | `2dd958dd037666afdc1808587ca4b2d1220f4272` | 42 passed |
| 5: CLI, CI and verification | `8a7fb19ce4df54abd989506ff332af5a5760aeed` | 60 passed, 1 skipped locally; eight CI jobs passed |
| 6: Docker and Compose | `64bf25101b4abca0670d9f9bcfe9a2e8d4595a77` | 60 passed, 1 skipped locally; 61 passed in container; nine CI jobs passed |
| 6.1: quotas, provenance and authenticated services | `e7d4438ac5d8939058fc71d6a5cab0b6e5457c0d` | 68 passed, 1 skipped locally; 69 container tests and all nine jobs passed |
| 7A: queue and PostgreSQL storage | `c538281f3d5d8598652dfa172db26f26e98af485` | 74 passed, 6 skipped locally; real distributed acceptance and all nine CI jobs passed |
| 7B: fenced recovery and migrations | `50c0afb96cfd71537dec589cdf1bcae3ad16061a` | 75 passed, 20 skipped locally; 76 container and 26 distributed tests, all nine CI jobs passed |
| 7C: measured scalability | `42001773d666b6ed998487aaed85f19123e3d520` | All nine CI jobs passed; eighteen measured batches, 864 logical results/attempts, evidence verified locally |
| 8: minimal kind deployment | `b209d9cdbf71452aa1faa19c48679e444284adfa` | All ten CI jobs passed; actual cluster scaling, restart, forced recovery, persistence and graceful drain |
| 8.1: optional API and safe JSON logs | `ed326254c7cd1077101ec7b2bb4a1d96ee2b9502` | 95 passed, 20 skipped locally with API extras; all ten CI jobs and actual HTTP/service experiment passed |

Latest local checks on 19 December 2026 in the Windows/Python 3.12 environment:

```powershell
.\.venv\Scripts\python -m pytest -q
# With API extras: 95 passed, 20 skipped (nineteen service tests and POSIX shutdown)

.\.venv\Scripts\python -m ruff check agentprobe tests/core examples/retail_agent docs/core/generate_contract_artifacts.py docker deploy
# All checks passed!

git diff --check
# No whitespace errors
```

Tests cover schema round trips/rejections, transactional rollback, idempotency,
cancellation, permissions, environment isolation, invocation correlation,
timeouts, partial traces, repeated/concurrent runs, privacy sentinels, fault
recovery, branches, mock provider calls, missing usage and local budget controls.

## Stage 5: execution infrastructure

The installed CLI now supports `validate-dataset`, `validate-runs` and `run`.
Single cases and JSON/JSONL batches support configuration files, repetitions,
seeds, concurrency, fault schedules, timeouts, live opt-in and one shared local
batch spending allowance. Each result is committed and exported as it finishes.
Shutdown stops new work and drains active runs. See [execution.md](execution.md).

Core CI covers Python 3.11–3.14 on Linux/Windows, covering package
installation, Ruff, offline tests, published JSON Schemas and installed CLI
smoke batches. [Stage 5 CI run 50462631290](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50462631290)
passed all eight matrix jobs. Local edge tests cover concurrent
tool correlation, swallowed infrastructure errors, adapter timeout classification,
deadline cancellation suppression and persistence/export recovery.

Core smoke fixtures are under `examples/retail_agent/`. An actual
engine-generated [compatibility RunRecord](examples/executed-run.json) matches
the `smoke-two-orders` fixture. The original hand-authored examples remain intact.

## Stage 6: Docker and Compose

Added a slim digest-pinned multi-stage image, non-root execution, hash-locked
dependencies, BuildKit caching, an allowlisted build context and a separate
container test target. Compose provides persistent results, CPU/memory/PID
limits, graceful shutdown and optional Redis/PostgreSQL supporting services.
There is no placeholder dashboard or distributed integration.

Docker was unavailable locally. The real acceptance script subsequently passed
in [GitHub Actions run 50463153717](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50463153717):
both images built, all 61 container tests passed, UID 10001 was checked, six
RunRecords completed/validated, and twelve unique completed records survived
across two batches with container recreation. All eight native matrix jobs
passed too. Supporting-service startup and health checks were not exercised.
See [docker.md](docker.md) for exact Windows/Linux commands.

## Stage 6.1 and Stage 7A

Live quotas now support configurable RPM/TPM and bounded waiting. Requests reserve
their conservative serialized size plus framing/output allowances instead of
always charging the 32768-token ceiling. Temporary local/HTTP 429 rate limits are
distinct from permanent spending exhaustion. Unknown billing is never free.
Existing metadata records effective variant, prompt hash/version, safe provider
configuration, token bounds, dataset fingerprint and source revision/code identity.
The safeguarded variant is prompt-only; seeds do not reproduce hosted responses.

[Stage 6.1 CI](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50474610166)
passed authenticated Redis/PostgreSQL startup, health, rejected unauthenticated
access and persistent values after recreation. It found/fixed Redis ACL permissions
after privilege drop and PostgreSQL loopback host authentication defaults.

Stage 7A adds stable batch/case/configuration/repetition logical identities,
separate attempt UUIDs, Redis task references, a durable PostgreSQL outbox and
unique immutable logical results. Each attempt retains an isolated SQLite
environment; shared results never use local RunStore. Exports stream from durable
storage explicitly, not after each result. Paid distributed execution is disabled.

[Stage 7A CI](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50475982882)
passed all nine jobs, including real service integration and two worker containers
completing twelve logical tasks/attempts after idempotent duplicate submission.
The valid exported JSONL and status counts are in `distributed-execution-evidence`.
The downloaded artifact hash matched GitHub; all twelve records validated locally
and confirmed two executing workers. One actual
[distributed compatibility record](examples/distributed-run.json) is committed.
See [distributed.md](distributed.md) and [handoff.md](handoff.md) for commands,
interfaces and verification evidence. Stage 7B closes the recovery gaps described
in the historical Stage 7A checkpoint.

## Stage 7B: recovery and correctness

PostgreSQL server-time leases/heartbeats, atomic ownership and increasing
generation/attempt fencing reject expired/stale workers. Concurrent reconcilers
recover abandoned attempts; Redis pending entries are reclaimed, completed
duplicates acknowledged, and missing published deliveries republished from
authoritative PostgreSQL with bounded scans and intervals. Stream cleanup deletes
only terminal tasks. Infrastructure retries preserve evidence and use bounded
backoff with explicit exhausted tasks included in batch completion. Genuine agent
execution failures are committed without infrastructure retry. Schema version 2
upgrades populated Stage 7A databases without volume deletion; stop older workers
and back up before migration. Paid distributed execution remains disabled.

[Stage 7B CI](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50486297411)
passed all nine jobs. The 26-test distributed suite covers three actual process
kills (claim, execution, commit-before-ACK), healthy heartbeat retention, stale
commits/renewals, concurrent recovery, duplicate pending messages, Redis stream
loss, authenticated dependency network outages, exhaustion/evidence, safe cleanup,
schema preservation, graceful shutdown and environment isolation. Standard Linux
container acceptance passed 76 tests; two worker containers again committed twelve
unique results. An existing Windows cancellation test was made deterministic
after CI exposed a floating-point timing boundary. At-least-once execution is
documented; unique logical results do not imply exactly-once external effects.

## Stage 7C: repeated measurements

The [committed experiment method](scalability.md) uses 48 equivalent offline tasks,
three rounds at 1/2/4 worker processes, alternating execution order, fixed seeds
and budgets. It includes actual retail/SQLite/snapshot execution and separately
labelled simulated I/O, records engine/process timing and service/connection
overhead, and collects hardware/cgroup/Docker resource allocations. All eighteen
measured samples completed with 864 unique logical results/attempts, zero errors
and zero recovery/exhaustion. The four-process CPU-oriented workload slowed to
0.834x baseline throughput; simulated I/O improved to 1.852x. The 1/2/4-process
median throughput was 4.630/4.472/3.863 tasks/s and 2.078/3.719/3.848 respectively.
Connection establishment and commit latency increased with replicas under fixed
half-CPU PostgreSQL limits. No general CPU-scaling or live-LLM claim is supported;
connection reuse remains a candidate requiring controlled validation. No pool or
Kubernetes added. Eight processes were omitted on the four-vCPU runner.

[Stage 7C CI](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50488251333)
passed all nine jobs. Artifact 17309837342 was downloaded, SHA-256 checked,
and its task identities, configurations, seeds, worker participation, final states
and median/speedup arithmetic independently validated. The full measured evidence
is committed in [benchmarks/observations.json](benchmarks/observations.json), with
the complete report and reproduction method in [scalability.md](scalability.md).

## Stage 8: final infrastructure milestone

Added a pinned local kind configuration and ordinary Kubernetes manifests:
configurable worker Deployment, one Redis and one PostgreSQL Deployment/Service
with PVCs, ConfigMaps, Secret references, resource requests/limits and authenticated
health probes. The existing distributed image, queue, schema migration, recovery
logic and CLI handle execution and export. An exec-only CLI utility pod has no
listener or Service. The only associated core change is optional `--worker-id`
for mapping lease ownership to pod names; UUID defaults and frozen contracts are
unchanged. No new scheduler, API/microservice, pool, tuning or monitoring stack.

[Stage 8 CI 50495667547](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50495667547)
passed all ten jobs, including the native matrix and existing Docker/distributed
acceptance (76 container tests, 26 distributed tests). The real kind v0.33.0 /
Kubernetes v1.37.0 demonstration verified:

- One worker completed six offline executions, then an idle SIGKILLed container
  exited 137 and restarted Ready in the same pod with restart count 0 to 1.
- Scaling to three pods produced three simultaneous active PostgreSQL owners.
  A confirmed active worker was SIGKILLed, its pod forcibly deleted, its old
  attempt abandoned, and its task committed at generation 2. The batch produced
  twelve unique results in thirteen attempts, with three participating workers.
- PostgreSQL pod recreation retained its PVC and byte-identical validated JSONL.
- Separate graceful pod deletion drained the original active attempt in 11.94
  seconds: one result/attempt and no recovery. Nineteen logical results committed
  in twenty attempts across all three cluster batches. The cluster was cleaned up.

Downloaded artifact 17312559167 matched its published SHA-256. All twelve exported
RunRecords, ownership/fencing evidence, uniqueness, result fingerprints,
persistence and graceful behavior were independently validated locally. Committed
[cluster evidence](kind-evidence.json) and an
[actual recovered record](examples/kubernetes-recovered-run.json) support review.
The README now includes architecture, verified recovery, benchmarks and the demo;
[kubernetes.md](kubernetes.md) gives exact startup, submission/export, failure
demonstration and cleanup commands. Node/disk failure, partitions and production
availability were not tested; deleting the kind cluster removes local volumes.
No local Windows Docker or cluster execution is claimed.

## Stage 8.1: optional local API and operational JSON logs

Implemented four typed endpoints under `agentprobe/api/`: offline batch
submission, authoritative workflow progress, bounded committed-result pages and
dependency readiness. FastAPI/Uvicorn and service drivers remain optional; the
standalone engine and default CLI output still work without them. The API uses
existing contracts, logical identities, outbox, PostgreSQL and Redis rather than
introducing a schema, scheduler or service layer. Paid execution is rejected.
Limits apply before parsing request bodies and to cases, repetitions, logical
tasks and result pages. Submissions never take server-side file paths.

Batch submission is idempotent (202), conflicting specifications return 409,
unknown batches 404, invalid/paid inputs 422 and unavailable dependencies safe
503 responses. After durable PostgreSQL submission, a Redis outage returns
accepted/deferred 202 for the existing worker reconciler to recover. Status
distinguishes pending, running, completed, exhausted, attempts, infrastructure
failures and committed results. Completed execution is not a correctness grade.
Partial result pages are supported, with documented live keyset limitations.

`agentprobe/operational.py` provides stdlib JSON logging to stdout with a strict
metadata allowlist and batch/task/attempt/worker/request correlation. Events
cover submission, publication, acquisition, execution, persistence, ACK,
expiry/recovery, retries/exhaustion and API/worker lifecycle. Credentials, private
rules, prompt/tool payloads and exception text are excluded. Operational records
are separate from execution traces. Successful heartbeats and idle worker polls
are silent; API requests produce completion/failure events. Existing CLI logging
is opt-in; Compose workers enable it. Trace redaction remains later work.

The Docker build adds separate optional `api` and `api-test` targets and hashed
web dependencies; Compose's optional API profile reuses existing services and
publishes only localhost. Existing worker images and kind manifests are preserved.
Swagger uses <http://127.0.0.1:8000/docs>; no frontend or authentication framework
was added. [api.md](api.md) gives exact startup, HTTP examples, lifecycle, logs,
verification, limitations and cleanup commands.

[Stage 8.1 CI 50511321916](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50511321916)
passed all ten jobs at ed32625. Actual results: local Windows with API extras
95 passed / 20 skipped; base/dev Windows 77 / 21; standard Linux container
78 / 20; real distributed/recovery suite 26 passed; focused API/log suite
20 passed. A real Uvicorn HTTP experiment observed pending, running, partial and
completed work, retrieved six valid unique logical results in six attempts,
checked pagination, duplicates/conflicts and paid rejection, and confirmed safe
readiness/errors during Redis/PostgreSQL outages. A durable deferred batch
recovered to one result/attempt after Redis returned; existing results survived
the PostgreSQL restart. Actual kind acceptance again passed scaling, forced
active-work recovery, exit-137 container restart, persistent export and graceful
drain. No local Windows Docker/cluster execution is claimed.

Artifact 17319705003 matched its published ZIP SHA-256. All six RunRecords and
152 actual operational events were independently checked for identity,
correlation, safe fields and progress. Actual service logs excluded generated
credentials and a private-rule sentinel. Committed [HTTP evidence](api-evidence.json),
[operational events](api-operational.jsonl) and an [actual RunRecord](examples/api-run.json)
preserve review inputs. No unresolved checks fail. One upstream Starlette/httpx
TestClient deprecation warning remains; the actual HTTP experiment passes
independently of TestClient. Frozen schemas/contracts and evaluator-owned files
remain unchanged.

Stage 8.1 file inventory:

| Change | Files |
| --- | --- |
| Added API and safe logs | `agentprobe/api/{__init__,__main__,app,middleware,models}.py`, `agentprobe/operational.py`, `agentprobe/distributed/errors.py` |
| Updated existing integration | `agentprobe/distributed/{cli,store,worker}.py`, `pyproject.toml` |
| Added API container verification | `docker/requirements-api.in`, `docker/requirements-api.txt`, `docker/verify_api.py` |
| Updated image and CI wiring | `docker/Dockerfile`, `docker/compose.yaml`, `.github/workflows/core-tests.yml` |
| Added focused tests | `tests/core/api/test_http.py`, `tests/core/test_operational.py` |
| Updated standalone import check | `tests/core/distributed/test_models.py` |
| Added docs and actual evidence | `docs/core/api.md`, `docs/core/api-evidence.json`, `docs/core/api-operational.jsonl`, `docs/core/examples/api-run.json` |
| Updated existing documentation | `README.md`, `implementation_plan.md`, `docs/core/{handoff,work-summary,progress}.md` |

## Stage status and remaining work

| Stage | Planned work | Status |
| --- | --- | --- |
| 5 | Execution CLI, offline core CI, expanded verification and handoff documentation | Completed at `8a7fb19ce4df54abd989506ff332af5a5760aeed` |
| 6 | Lightweight non-root Docker image and Compose services with resource controls | Completed and verified on Ubuntu CI; local Docker unavailable |
| 6.1 | Live quota/provenance corrections and authenticated service persistence | Completed and verified in CI |
| 7A | Redis task references, PostgreSQL unique logical results and on-demand exports | Completed and verified in CI |
| 7B | Leases, retries, abandoned-task/stale-worker/outage recovery tests | Completed; all nine CI jobs passed |
| 7C | Equivalent-workload 1/2/4/(optional 8)-worker benchmarks | Completed; repeated measured evidence verified and committed |
| 8 | Minimal kind deployment, probes, secrets, resources, CLI and actual cluster acceptance | Completed; all ten CI jobs passed |
| 8.1 | Optional local REST API, bounded workflow/results interface and safe operational JSON logs | Completed; actual HTTP and all ten CI jobs passed |

Standalone offline execution remains available without Docker or distributed
services. Docker configuration, locked dependencies, optional supporting services
and verification instructions are in [docker.md](docker.md). No local container
builds or Kubernetes deployments have been completed locally. Distributed
normal-path/recovery tests and repeated throughput measurements passed remotely
on the recorded Ubuntu GitHub Actions host. Actual kind deployment/scaling/recovery
and persistence also passed there; no local Windows Docker result is claimed.

## Current limitations and sequential handoff

- The reference agent supports JSON commands and simple inventory requests; it is
  not a general natural-language planner.
- Python adapters execute as trusted host-process code. Interface restrictions
  do not provide a security boundary against malicious Python introspection.
  Docker alone would not provide a hardened sandbox for untrusted code either.
- The live adapter supports Chat Completions-compatible models; Responses-only
  models are outside its current scope. Real provider interoperability remains
  unverified because testing has used mocks only.
- API cost controls depend on configured pricing and safe request bounds. The
  byte-based input allowance is not a universal tokenizer or billing guarantee.
- Independent distributed workers now support post-commit ACK and unique logical
  results, expiring leases, fenced recovery and bounded retries. Shared paid rate
  limits/budgets are unimplemented, so paid distributed work is disabled.
- The API has no authentication and returns complete evaluator-private traces;
  it is for trusted localhost demonstrations only. Live keyset pagination is not
  a snapshot: refresh from the beginning after completion and deduplicate run IDs.
  Page record counts are bounded, but trace byte size varies. Operational log
  allowlisting is not configurable RunRecord trace redaction.
- The SQLite simulator prioritizes atomic snapshots over large-catalog query
  performance. The current test suite is offline and has been run locally on
  Python 3.12; the Stage 5 CI matrix also passed on Python 3.11–3.14 on Linux/Windows.
- The next account inherits the latest tested core implementation, imports
  `agentprobe.contracts` independently, and implements `grade_run(case, run)` against persisted
  RunRecords. Grader, dataset, analytics and dashboard work remains B's scope.

One early CLI smoke attempt hit an unclassified persistence error. Later native
batches, fresh-install checks and CI passed; export/recovery protections and
tests were added, but the original cause was not established. See the handoff
for this and other remaining limitations.

Stage 8.1 is complete, committed and pushed. Infrastructure architecture is
frozen and work is stopped for the project understanding phase. Further
implementation requires explicit user authorization. Evaluation algorithms,
datasets, experiments and analysis remain future work.
