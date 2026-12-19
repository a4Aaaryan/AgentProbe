# AgentProbe core handoff

Updated: 19 December 2026. Branch: `core`. Continue sequentially from this branch;
do not merge into main. Current authorized batch: Stage 7B and Stage 7C.
Stop after Stage 7C for independent verification; Kubernetes is not authorized.
Inherit the latest tested implementation.

## Exact checkpoints and stage status

Latest implementation commit, verified natively and by all nine CI jobs:

`c538281f3d5d8598652dfa172db26f26e98af485`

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
| 7B: recovery/correctness | Implemented; real-service CI in progress |
| 7C: measured scalability | Not started; no benchmark claims |
| 8: Kubernetes | Not started |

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
| `agentprobe/cli.py`, `agentprobe/__main__.py` | Execution/validation commands and cooperative signal handling |
| `examples/retail_agent/` | Small smoke cases and lost-response configuration; not evaluation data |
| `tests/core/` | Offline core unit/integration/schema/CLI/shutdown/storage tests |
| `docs/core/examples/` | Wire examples and an actual execution-generated compatibility RunRecord |
| `docs/core/schemas/` | Published v1 JSON Schemas |
| `docker/`, `.dockerignore` | Images, Compose, hash locks, local-secret generator and actual Docker acceptance script |
| `.github/workflows/core-tests.yml` | Python/OS matrix and Docker acceptance job |
| `implementation_plan.md` | Updated sprint priorities and two/three-stage stopping rule |

The next account can continue infrastructure and later grading work. Keep infrastructure changes in
core-owned paths; leave grader, metrics, regression, datasets, experiments,
dashboard, tests/eval and docs/eval implementations to that workstream.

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

- Current native Windows/Python 3.12 suite: **74 passed, 6 skipped**. Five tests
  require real services and one sends real POSIX SIGTERM. All are exercised in
  the explicit Linux CI/container workflows rather than simulated locally.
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
  tests plus five real-service tests). Native Windows remains 74 passed / 6 skipped.
- CI artifact `distributed-execution-evidence` in that Stage 7A run contains
  actual PostgreSQL-exported `actual-runs.jsonl` and `status.json`. These are
  real distributed compatibility inputs in addition to the committed native
  example below. The archive was downloaded and checked against GitHub's SHA-256;
  all twelve records validated locally, with two distinct executing worker slots.
  Downloaded full evidence stays under ignored runs/stage7a-ci-evidence/.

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

No live paid calls were made. No throughput benchmark was run and no speedup is
claimed.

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

Stage 7B is not implemented: no expiring leases, abandoned-task reconciliation,
automated execution retries or outage recovery loops. A hard-killed attempt or
a duplicate encountered while its peer runs may remain pending/running until
Stage 7B adds recovery. Do not claim exactly-once execution or deploy this as a
recovery-complete scheduler. Unique committed results are a separate guarantee.
Stage 7C benchmarks and Stage 8 remain unstarted. Stop here for user review.

Paid distributed execution must remain disabled until a reliable, tested global
budget/rate coordinator exists. Preserve the single-process LocalGovernor and
standalone live adapter. Local budget reservations are not distributed controls.

No Kubernetes manifests or cluster deployment have been implemented or tested.
No paid cloud deployment is required. Stage 8 follows reliable distributed
execution and targets a local kind/Minikube cluster suitable for a 16 GB laptop.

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
  Desktop and cluster deployment remain unverified. No throughput/scaling or
  crash/lease/outage recovery claims follow from this acceptance run.
- Stage 7A has no abandoned-work recovery, automatic execution retries or
  connection pool. Dependency errors exit the worker with work unacknowledged.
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
2. Inspect the latest Docker CI result and run `python docker/verify.py` locally.
   Resolve any actual container failures before moving to distributed execution.
3. Wait for user authorization, then implement Stage 7B: lease expiry/renewal,
   fenced recovery, bounded retries and reconciliation. Reuse the existing
   PostgreSQL generation/owner checks, immutable commits and outbox. Keep paid
   distributed execution disabled until global controls are genuinely tested.
4. Test duplicate delivery, termination during execution and after commit/before
   ACK, expired leases, concurrent recovery, stale commits, Redis/PostgreSQL
   temporary outages, isolation and permanent failure/retry exhaustion.
5. Benchmark identical offline workloads with 1, 2, 4 and optionally 8 workers;
   report measured counts, time, throughput, speedup, errors/recovery and hardware.
6. Only then implement/test local Kubernetes with scaling and pod-termination
   recovery. Before external-agent/Marico integration add configurable trace
   redaction and synthetic-data privacy checks. Stop after the next authorized
   two/three-stage batch. Evaluation/dashboard integration is separate work.

## Verification update

Latest implementation `c538281f3d5d8598652dfa172db26f26e98af485` passed the
remote nine-job workflow and local native checks. Only this handoff and matching
documentation updates follow it; those contain no execution changes. All
deliverable source and documentation are committed/pushed at the final handoff;
ignored local verification artifacts remain under runs/. Unverified work is
limited to the explicitly listed environments/features. Stage 7A is committed;
Stage 7B/7C/8 have not started. Work is paused before Stage 7B.
