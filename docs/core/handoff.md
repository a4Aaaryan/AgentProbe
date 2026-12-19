# AgentProbe core handoff

Updated: 19 December 2026. Branch: `core`. Continue sequentially from this branch;
do not merge into main. Current authorized batch: Stage 8.1 only, then stop.
Stage 8 passed independent review at 226c9b0. Stage 8.1 is complete: an optional
trusted-local API and safe operational JSON logs reuse the existing architecture.
All ten CI jobs passed, including actual HTTP/service and kind acceptance.
Infrastructure architecture is frozen. Work is stopped for the project
understanding phase; further implementation requires explicit user authorization.
Inherit the latest tested implementation.

## Exact checkpoints and stage status

Latest implementation commit, verified natively and by all ten CI jobs:

`ed326254c7cd1077101ec7b2bb4a1d96ee2b9502` (Stage 8.1)

Stage 8 final verified handoff: `226c9b07f2c9bb9c3292244bfe3e1311a60f5d5c`.
Stage 8 tested implementation: `b209d9cdbf71452aa1faa19c48679e444284adfa`.

Stage 7C measured implementation: `42001773d666b6ed998487aaed85f19123e3d520`.
Stage 7B independently verified checkpoint: `50c0afb96cfd71537dec589cdf1bcae3ad16061a`.
Initial Stage 7C harness: `9d879776226dcb8670f0c687c025cd4ca87bc4af`.
The final Stage 7B/7C handoff `fc60f3d8107a520dcf942bcbe6495f64d8977c6f`
passed independent review. Stage 8 passed existing checks plus the actual kind
job. Stage 8.1 passed that complete workflow plus real API acceptance. Final
documentation/evidence follows its tested implementation checkpoint.

Final Stage 6.1 correction checkpoint:

`e7d4438ac5d8939058fc71d6a5cab0b6e5457c0d`

Stage 5 commit:

`8a7fb19ce4df54abd989506ff332af5a5760aeed`

Historical contract checkpoint (not a new development base):

`25a734deb3a9e2987fd01a99628d21739b758ff1`

The final documentation checkpoint may follow the latest implementation commit;
it does not change execution code. Use `git rev-parse HEAD` for the exact checked
out revision. [work-summary.md](work-summary.md) describes Stages 0–4 in detail.

| Stage | Status |
| --- | --- |
| 0: shared contracts | Implemented, validated and frozen |
| 1: retail environment/adapters | Implemented and offline tested |
| 2: execution/tracing/storage | Implemented and offline tested |
| 3: chaos/multi-turn | Implemented and offline tested |
| 4: live provider adapter | Implemented; HTTP mocks only, no paid calls |
| 5: CLI/CI/verification | Completed; native clean install and CI matrix passed |
| 6: Docker/Compose | Completed and verified on Ubuntu CI; local Docker unavailable |
| 6.1: targeted corrections | Completed; quotas/provenance and real authenticated service persistence verified |
| 7A: distributed queue/storage | Completed; real services and two independent worker containers verified |
| 7B: recovery/correctness | Completed; native and all nine real-service CI jobs passed |
| 7C: measured scalability | Completed; eighteen repeated samples, measured evidence committed |
| 8: Kubernetes | Completed; actual kind scaling, forced recovery, restart, drain and persistence verified |
| 8.1: local API and JSON logs | Completed; real HTTP, outage/outbox recovery, privacy/correlation and all ten CI jobs verified |

No evaluation algorithms, golden dataset, analytics implementation or dashboard
were added. No Marico repository was accessed or modified.

## Repository structure and responsibilities

| Path | Responsibility |
| --- | --- |
| `agentprobe/contracts.py` | Frozen v1 Pydantic wire contracts; safe standalone import for graders |
| `agentprobe/adapters/` | Observable adapter interface, reference/scripted/defective/external agents and live HTTPX adapter |
| `agentprobe/environments/` | Private transactional SQLite retail simulation and eight authorized tools |
| `agentprobe/engine/` | Single/batch execution, budgets, errors and local API spending governor |
| `agentprobe/tracing/` | Monotonic sequencing, clock and event recording |
| `agentprobe/chaos/` | Scheduled/seeded faults, mock HTTP transport and restricted branch predicates |
| `agentprobe/storage/` | Standalone SQLite RunStore and portable JSONL export |
| `agentprobe/provenance.py` | Dataset/configuration/code identity and source revision metadata |
| `agentprobe/distributed/` | Optional task identities, Redis references, PostgreSQL outbox/results, offline worker and on-demand export |
| `agentprobe/api/` | Optional bounded local HTTP submission, progress, result pages and readiness; Swagger |
| `agentprobe/operational.py` | Stdlib JSON operational logging with allowlisted safe metadata |
| `deploy/` | Minimal kind configuration, Kubernetes manifests and actual cluster acceptance/evidence scripts |
| `agentprobe/cli.py`, `agentprobe/__main__.py` | Execution/validation commands and cooperative signal handling |
| `examples/retail_agent/` | Small smoke cases and lost-response configuration; not evaluation data |
| `tests/core/` | Offline core unit/integration/schema/CLI/shutdown/storage tests |
| `docs/core/examples/` | Wire examples and an actual execution-generated compatibility RunRecord |
| `docs/core/schemas/` | Published v1 JSON Schemas |
| `docker/`, `.dockerignore` | Images, Compose, hash locks, local-secret generator and actual Docker acceptance script |
| `.github/workflows/core-tests.yml` | Python/OS matrix and Docker acceptance job |
| `implementation_plan.md` | Updated sprint priorities and two/three-stage stopping rule |

Infrastructure is frozen after Stage 8.1. Future authorized evaluation work owns
graders, metrics, regression, datasets, experiments, dashboard, tests/eval and
docs/eval; none was implemented during this infrastructure sprint.

## Environment and exact native commands

Requirements: Python 3.11+, Git and network access for initial dependencies.
Offline execution afterward requires neither API credentials nor Redis,
PostgreSQL, Docker or Kubernetes.

```text
git clone --branch core https://github.com/a4Aaaryan/AgentProbe.git
cd AgentProbe
python -m venv .venv
```

PowerShell:

```powershell
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m ruff check agentprobe tests/core examples/retail_agent docs/core/generate_contract_artifacts.py docker
.\.venv\Scripts\agentprobe validate-dataset examples/retail_agent/smoke.json
.\.venv\Scripts\agentprobe run --dataset examples/retail_agent/smoke.json --agent reference --repeats 2 --concurrency 2 --seed 41 --timeout 30 --output-dir runs/smoke
.\.venv\Scripts\agentprobe validate-runs runs/smoke/runs.jsonl
.\.venv\Scripts\agentprobe run --dataset examples/retail_agent/order.json --fault-schedule examples/retail_agent/lost-response.json --output-dir runs/lost-response
```

Linux uses `.venv/bin/python` and `.venv/bin/agentprobe` in the same commands.
See [execution.md](execution.md) for every CLI option, configuration precedence,
input formats, privacy, persistence and exit codes. The CLI executes agents;
it does not grade task success.

## Actual validation and compatibility fixture

- Current native Windows/Python 3.12 with API extras: **95 passed, 20 skipped**.
  Base/dev installation: **77 passed, 21 skipped**, including the optional HTTP
  module skip. Nineteen tests require real services and one sends real POSIX
  SIGTERM; explicit Linux CI/container workflows exercise them.
- Ruff passed for core modules, tests, examples, contract artifact generator and
  Docker helper scripts. `pip check` reported no broken requirements.
- Fresh local clone of Stage 5 installed as a non-editable wheel in a clean
  virtual environment. Import resolved to its site-packages rather than the
  original working tree. Tests and Ruff passed there; the installed CLI completed
  and validated six executions from outside the source checkout.
- [Stage 5 CI run 50462631290](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50462631290)
  passed all eight Python 3.11–3.14 Linux/Windows jobs: installation, tests, Ruff,
  published schema validation, installed CLI batch and artifact upload.
- Stage 6 native tests passed without modifying frozen contracts. Compose YAML
  parsed successfully; Python/Redis/PostgreSQL image digests were resolved from
  Docker Hub. The pinned builder produced a native package wheel. All locked
  runtime/test dependencies resolved to hash-verified CPython 3.12 Linux x86_64
  wheels. These checks are not equivalent to running Docker.
- [Stage 6.1 CI 50474610166](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50474610166)
  passed all nine jobs, including 69 container tests, authenticated Redis and
  PostgreSQL health/connectivity, rejected unauthenticated access and persistent
  data after recreation. Native quota/429/provenance regressions passed.
- [Stage 7A CI 50475982882](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50475982882)
  passed all nine jobs, including the new real service integration suite and
  independent-worker acceptance. Twelve logical results and twelve attempts
  completed after submitting the same explicit batch twice, then exported to
  valid JSONL. Distinct intentional batches and concurrent isolated writes are
  tested. This is correctness evidence, not a throughput benchmark.
- Detailed Stage 7A logs: 75 passed / 5 service tests skipped in the standard
  Linux container; 11 passed in the explicit distributed suite (six identity/import
  tests plus five real-service tests). Those counts are historical Stage 7A evidence.
- CI artifact `distributed-execution-evidence` in that Stage 7A run contains
  actual PostgreSQL-exported `actual-runs.jsonl` and `status.json`. These are
  real distributed compatibility inputs in addition to the committed native
  example below. The archive was downloaded and checked against GitHub's SHA-256;
  all twelve records validated locally, with two distinct executing worker slots.
  Downloaded full evidence stays under ignored runs/stage7a-ci-evidence/.
- [Stage 7B CI 50486297411](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50486297411)
  passed all nine jobs: eight native matrix jobs plus Docker acceptance. The
  standard Linux image passed 76 tests (19 service skips); the distributed suite
  passed 26 tests, including actual worker-process kills at claim, execution and
  post-commit/pre-ACK, real Redis/PostgreSQL network interruptions, expiry and
  stale-owner fencing, concurrent recovery, Redis stream loss, failed attempt
  evidence/exhaustion, terminal-only cleanup, populated schema upgrade and drain.
  Independent worker containers again committed twelve unique logical records.
  One older Windows cancellation test exposed floating-point timing; a controlled
  clock and explicit wait signal now make the test deterministic.
- [Stage 7C CI 50488251333](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50488251333)
  passed all nine jobs, including the 76-container/26-distributed acceptance tests
  and the repeated offline experiments. Eighteen measured batches committed 864
  unique logical results in 864 attempts with zero execution errors, exhaustion
  or recovery. All configured worker processes participated in every batch.
  Artifact 17309837342 matched its SHA-256 locally; identities, seeds, fingerprints,
  counts, final state checks and median/speedup calculations were independently
  verified. Complete observations, cases and diagnostics are committed under
  [benchmarks/](benchmarks/observations.json).
- [Stage 8 CI 50495667547](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50495667547)
  passed all ten jobs. Existing checks remained 75 native tests on Windows
  (20 service/POSIX skips), 76 standard container tests and 26 distributed tests.
  A real kind v0.33.0/Kubernetes v1.37.0 cluster deployed the full existing system,
  completed six single-worker executions, restarted a SIGKILLed container in its
  existing pod and scaled to three workers with three confirmed active owners.
  A deliberately killed active worker exited 137, its pod was forcibly removed,
  and lease recovery committed twelve unique results in thirteen attempts.
  Three workers contributed results. PostgreSQL pod recreation preserved its PVC
  and byte-identical exports. A separate normal pod deletion drained the original
  active attempt in 11.94 seconds with no retry. The fresh cluster was deleted.
- Artifact 17312559167 (`kind-execution-evidence`) matched published ZIP SHA-256
  `f49ffe07f6c337196b78fbb6748adc20aa99f6cb91e35c0b8d13efca1d4e7ca4`.
  All twelve exported records validated locally against frozen contracts; active
  ownership, failure/restart, generation-2 recovery, unique results, fingerprints,
  persistent bodies and graceful drain were independently checked. Raw evidence
  is [kind-evidence.json](kind-evidence.json); an actual recovered record is
  [examples/kubernetes-recovered-run.json](examples/kubernetes-recovered-run.json).
- [Stage 8.1 CI 50511321916](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50511321916)
  passed all ten jobs at ed32625: 78 standard Linux container tests, 26 real
  distributed/recovery tests, 20 focused API/log tests, the full native matrix,
  authenticated service persistence, actual HTTP acceptance and actual kind.
  HTTP observed pending/running/partial/completed progress, paginated six valid
  unique results in six attempts, and rejected conflicting/paid submissions.
  Duplicate HTTP submission created no extra logical task or result. During a
  Redis outage, HTTP returned readiness 503 and durable accepted/deferred 202;
  recovery produced one result in one attempt. PostgreSQL outage returned safe
  503 responses; existing results remained available after restart. Kind again
  verified three active workers, forced recovery (12 results / 13 attempts),
  exit-137 container restart, persistent export and separate graceful drain.
- API artifact 17319705003 matched ZIP SHA-256
  `b8f27dd08f9ad132283d981c903b8cbe44496bfd56c95933e851be1b94322dc7`.
  Six frozen RunRecords and 152 actual operational events were independently
  checked for unique identities, acquisition/execution/persist/ACK correlation,
  safe fields and request-to-batch correlation. Actual service logs excluded
  generated credentials and a private-rule sentinel. Committed evidence is in
  [api-evidence.json](api-evidence.json), [api-operational.jsonl](api-operational.jsonl)
  and [examples/api-run.json](examples/api-run.json). There are no unresolved
  failing checks; one upstream Starlette/httpx TestClient deprecation warning
  remains. Real Uvicorn HTTP verification passes independently of TestClient.

Actual engine-generated artifact:
[examples/executed-run.json](examples/executed-run.json), run ID
`1cbdf046e59b4e2fb4e9ce28c080a15f`. Its case is `smoke-two-orders` in
`examples/retail_agent/smoke.json`. It records two independently correlated order
operations and their observed committed mutations, with unknown offline token
usage/cost left null. A test validates its JSON round trip. The older
`examples/run.json` is a hand-authored wire example, not this execution artifact.

Actual distributed compatibility fixture:
[examples/distributed-run.json](examples/distributed-run.json), attempt/run ID
`bcc21e0f-0748-4628-8a49-5d24a4a25eab`. It was selected from the verified Stage 7A
PostgreSQL JSONL export, case `smoke-two-orders`. Its metadata includes the logical
task/batch/configuration/repetition identity, separate attempt UUID, worker and
source revision `c538281f3d5d8598652dfa172db26f26e98af485`. It is not a fabricated
successful trace. Use the source case in examples/retail_agent/smoke.json.

No live paid calls were made. Stage 7C's separately documented offline benchmark
is the only throughput evidence; the compatibility/API checks are not benchmarks.

## Docker build and execution status

Docker CLI is absent from this local environment. The local verifier reports a
blocker rather than claiming a local build. The remote
[Stage 6 workflow 50463153717](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50463153717)
completed successfully at its historical Stage 6 SHA. Both images built;
61 container tests passed (including POSIX shutdown), UID 10001 was verified,
the first batch saved/validated six records and a recreated container retained
them while adding six more. The acceptance script confirmed twelve unique
completed records and printed PASS. All eight native matrix jobs also passed.

Exact local acceptance commands after installing Docker Desktop with Linux
containers (Windows), or Docker Engine and Compose v2 (Linux):

```text
docker info
python docker/verify.py
python docker/verify_distributed.py
python docker/verify_api.py
```

The verifier builds both targets, runs container tests, checks UID 10001,
executes/validates six records and recreates the container to check that twelve
records persist across the two batches. It preserves a uniquely named result
volume. Manual build, export, configuration, secrets and resource commands are
in [docker.md](docker.md). The supporting Redis/PostgreSQL profile is optional
and is not connected to the standalone engine. The distributed profile connects
actual workers to both services. There is no fake dashboard. See
[distributed.md](distributed.md) for exact submission, scaling, status and export
commands. Authentication/readiness and file-backed secret permissions are now
explicit; existing initialized PostgreSQL volumes need deliberate auth migration.

## Distributed execution, recovery and Kubernetes

Stage 7A is implemented: explicit batch/case/configuration/repetition identity,
Redis Streams task references, PostgreSQL task payloads/attempts/outbox/results,
unique immutable logical results, normal-path post-commit ACK, bounded concurrent
offline consumers and explicit streaming JSONL export. Each attempt uses its own
SQLite environment; standalone RunStore is unchanged and never shared by workers.

Stage 7B adds PostgreSQL-time leases/heartbeats, generation/UUID fencing,
concurrent abandoned-task recovery, Redis pending reclaim and terminal ACK/cleanup,
and periodic bounded PostgreSQL reconciliation even after published Redis work
vanishes. Infrastructure retries have backoff and explicit exhausted tasks;
failed RunRecords/exception types remain attempt evidence. Agent mistakes are
final execution records, not infrastructure retry triggers. Batch `finished`
includes exhausted tasks. Temporary service calls have bounded retries; prolonged
outages exit safely, requiring another/restarted worker. Delivery/execution is
at least once; unique committed results do not establish exactly-once execution.

Schema version 2 upgrades Stage 7A data transactionally, without deleting volumes.
Stop old Stage 7A workers and back up PostgreSQL before `distributed init`;
mixed old/new workers are unsupported. Recovery configuration and exact boundaries
are in [distributed.md](distributed.md). Stage 7C measurements and reproduction
are in [scalability.md](scalability.md). With fixed shared service limits,
1/2/4-process median throughput was 4.630/4.472/3.863 tasks/s for CPU-oriented
retail execution (1.000/0.966/0.834x), and 2.078/3.719/3.848 for separately
labelled simulated I/O (1.000/1.790/1.852x). No CPU scaling benefit was observed.
Connection/commit latency rose with replicas; resource/service causality has not
been isolated, and no pool was introduced. Do not extrapolate to live LLM work.
Stages 7B/7C passed independent review. Stage 8 and Stage 8.1 are now complete;
work is stopped.

Paid distributed execution must remain disabled until a reliable, tested global
budget/rate coordinator exists. Preserve the single-process LocalGovernor and
standalone live adapter. Local budget reservations are not distributed controls.

Stage 8 adds a one-node local kind deployment with the existing distributed
image/CLI, configurable worker replicas, single-instance Redis/PostgreSQL
Deployments/PVCs, ConfigMaps, Secret-file references, authenticated probes,
requests/limits and graceful shutdown. An optional worker-id flag maps pod names
to lease owners; generated UUID defaults outside Kubernetes and fencing remain
unchanged. No new scheduler, service layer, pool or performance optimization.

Run `python deploy/verify_kind.py` with Docker, kind v0.33.0 and kubectl v1.37.0.
It creates a fresh private-context cluster, demonstrates actual scaling/failure/
persistence/drain, saves synthetic evidence and deletes its own cluster.
`--cluster-name agentprobe-demo --keep-cluster` retains it for exploration;
cleanup is `kind delete cluster --name agentprobe-demo`. Exact startup,
submission/export and manual commands are in [kubernetes.md](kubernetes.md).
The README includes architecture, verified recovery, benchmark results and demo.
The cluster is a local demonstration, not production readiness or a hardened
sandbox. No paid cloud deployment is required or performed.

## Stage 8.1 local API demonstration

The optional API reuses frozen EvaluationCase/RunConfig/RunRecord contracts,
logical task identity, PostgreSQL lifecycle/results, Redis and the existing
transactional outbox. No schema, worker scheduler or kind manifest changed.
Four endpoints expose submission (202), progress, bounded partial result pages
and dependency readiness. Conflicts return 409, unknown batches 404 and invalid
or paid configurations 422. Errors omit internal exception details. Redis
publication failure after durable submission leaves accepted work for the
existing worker reconciler. At-least-once execution remains the guarantee.

Exact Docker startup and acceptance commands:

```text
python docker/create_local_secret.py
docker compose -f docker/compose.yaml --profile distributed --profile api up -d --build redis postgres worker api
python docker/verify_api.py
```

Swagger is <http://127.0.0.1:8000/docs>. The verifier creates and cleans its own
separate Compose project. [api.md](api.md) contains exact HTTP submission,
progress, pagination, native startup and cleanup commands, limits, safe logging
examples, and the actual CI/artifact evidence. Manual demo cleanup:

```text
docker compose -f docker/compose.yaml --profile distributed --profile api down
```

The API binds localhost by default, has no authentication and returns complete
evaluator-private traces. It is only for trusted local demonstrations. Request
body/case/repetition/task/page bounds apply; trace byte size is not fixed. Live
keyset pagination is not a snapshot: refresh from the beginning after completion
and deduplicate by run_id. Completed execution does not mean correct agent
behavior. Structured operational stdout logs are separate from RunRecord traces;
the safe allowlist does not implement configurable trace redaction. API logging
is enabled automatically; existing CLI output remains unchanged unless
AGENTPROBE_LOG_JSON=1 (enabled for Compose workers). No idle worker polls or
successful heartbeats are logged. Individual HTTP requests still produce events.

## Known bugs, limits and unverified work

- One early CLI batch hit an unclassified persistence failure after four records.
  It was not reproduced by reruns or a 36-run diagnostic batch. Export now uses
  unique temporary files, fsync and bounded permission-error retries; tests verify
  durable recovery after an export failure. Do not claim the original root cause
  was established. SQLite remains the source of truth.
- RunStore's JSONL export supports one writer process per output directory.
  Separate output directories are required for independent standalone processes.
  Rebuilding the complete export after each record favors simplicity over very
  large-batch performance. Distributed workers use PostgreSQL instead and export
  on demand, without regenerating JSONL after each result.
- Graceful shutdown drains active runs and leaves unstarted jobs unexecuted.
  OS hard kills lose in-flight standalone traces. Timeouts require cooperative
  async adapters; malicious/blocking Python is outside these guarantees.
- Python adapters are trusted host-process code. Interface privacy tests are not
  isolation from arbitrary Python introspection. Docker alone is not a hardened
  sandbox for untrusted execution.
- ReferenceAgent supports explicit JSON commands and simple inventory text;
  it is not a general language planner.
- Live provider interoperability has only been mock-tested. Chat Completions
  compatibility, configured pricing and safe request bounds are required; the
  byte-based reservation is not a universal tokenization/billing guarantee.
- Container builds, native behavior, authenticated service persistence and real
  distributed normal-path execution passed Ubuntu CI. Local Windows Docker
  Desktop remains unverified; actual local-kind deployment passed on Ubuntu CI.
  Node failure, partitions, disk loss and multi-node failover were not tested.
  PVCs survive pod recreation but not deleting the kind cluster. Stage 7B recovery tests passed
  remotely; Stage 7C measurements apply only to the recorded offline fixtures and
  fixed shared resources. Simulated waiting speedup is not computational scaling.
- No connection pool is implemented. Prolonged dependency failure exits after
  bounded retries, leaving work for another/restarted worker. Heartbeat loss
  cancels cooperative work and stale commits remain fenced. Hard-killed processes
  lose in-memory traces; attempt identity/expiry diagnosis remain durable.
  Do not delete pending streams or manually overwrite committed logical results.
- The safeguarded live variant is prompt-based only; deterministic environment
  checks are common to all variants. Rate limits are configurable and temporary
  rate pressure is distinct from spend exhaustion. Unknown 429 billing remains
  unknown. Hosted response reproducibility is not guaranteed by recorded seeds.
- Local verification clones, environments, wheel downloads and execution output
  are under ignored `runs/`. They are disposable local artifacts, not missing
  source deliverables. Do not transfer their venvs to another machine.

## Contracts and grading integration

`contracts.py`, the shared interface document and published schemas are unchanged
from the frozen Stage 0 base. No contract changes are proposed; record future
requests in [contract-change-requests.md](contract-change-requests.md) and notify
the user before changing shared interfaces.

The next account can implement `grade_run(case, run) -> EvaluationResult` using
only `agentprobe.contracts` and the complete persisted RunRecord. It must not
need to import engine/environment internals or replay provider calls. A minimal
consumer is in [execution.md](execution.md#consuming-results-in-the-grading-engine).
Use the complete EvaluationCase separately for private expected outcomes and
rules; these must never enter agent context. Use observed state_mutation events,
not agent claims, to check committed effects. Execution status is separate from
task correctness, and null usage/cost must remain unknown.

## Recommended next steps

1. Check out the latest core commit and rerun native tests/CLI smoke commands.
2. Inspect the latest ten-job CI result and committed API/kind evidence. With the
   required local tools, optionally reproduce `python docker/verify_api.py` and
   `python deploy/verify_kind.py` and their documented demonstrations.
3. Enter the project understanding phase. Infrastructure architecture is frozen;
   keep paid distributed execution disabled. Further implementation requires
   explicit user authorization.
4. Future evaluation algorithms consume frozen RunRecords from the latest tested
   core; infrastructure fixtures are not a golden dataset. No grading, datasets,
   analysis, dashboard or additional infrastructure is authorized by this handoff.
5. Before external-agent/Marico integration add configurable trace redaction and
   synthetic-data privacy checks. No such integration was done here.

## Verification update

Stage 7B at `50c0afb96cfd71537dec589cdf1bcae3ad16061a` and Stage 7C at
`42001773d666b6ed998487aaed85f19123e3d520` passed their full nine-job workflows.
Stage 8.1 at `ed326254c7cd1077101ec7b2bb4a1d96ee2b9502` passed all ten jobs,
including actual HTTP/service and kind acceptance, and downloaded evidence was
independently checked. Only final documentation and evidence follow that implementation
checkpoint; execution code is unchanged. All deliverables are committed/pushed
at handoff. No branch merge, paid run or evaluation implementation was performed.
Work is stopped after Stage 8.1 for project understanding. The infrastructure
architecture is frozen; further implementation requires explicit authorization.
