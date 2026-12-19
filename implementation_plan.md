# AgentProbe core implementation plan

Owner: Account A. Working branch: `core`. The next account will continue
sequentially from the latest tested commit; parallel development has ended.
The Final Infrastructure Sprint brief supersedes older conflicting requirements.
Complete two or three stages per user-authorized batch, then stop for review.
Current batch: Stage 8.1 only, then stop. The Stage 8.1 Final Infrastructure
Implementation brief is the latest authority. Stage 8 passed independent review
at 226c9b0. Stage 8.1 is complete at ed32625: all ten jobs passed in CI 50511321916,
including real HTTP/service and kind verification. Documentation/evidence follows.
Infrastructure architecture is frozen. Stop for the project understanding phase;
further implementation requires explicit user authorization.

## Collaboration and invariants

- Work only in this isolated core checkout; never merge, force push, or edit evaal.
- Own contracts, adapters, engine, tracing, environments, chaos, storage, CLI,
  examples/retail_agent, tests/core, docs/core, core CI, package configuration,
  README, .env.example, docker/ and deploy/ and their associated core tests.
- Do not edit graders, metrics, regression, datasets, experiments, dashboard,
  tests/eval, docs/eval or eval CI. Do not create a placeholder dashboard service.
- Commit and push each completed milestone independently. The next account
  inherits the latest tested implementation; Stage 0 is historical contract
  provenance only. Do not merge into main.
- Freeze contracts after Stage 0. Record proposed changes in
  docs/core/contract-change-requests.md and notify the user before changing them.
- Keep evaluator outcomes/rules, future turns and hidden reasoning out of agent
  context. Reference agents use only current/past messages and permitted tools.
- Preserve deterministic, API-key-free offline execution and per-run SQLite.
- Never run paid experiments without explicit opt-in and an approved budget.

## Stage 0 — shared contracts (first handoff)

Deliver an installable Python 3.11+ package using Pydantic v2, asyncio, SQLite,
Typer and HTTPX. Declare evaluation (NetworkX, NumPy, Pandas, SciPy), dashboard
(Streamlit) and optional ML (scikit-learn) extras so B need not edit pyproject.

Define versioned EvaluationCase, TraceEvent, RunConfig, RunRecord,
EvaluationResult and Violation models. Include typed declarative trajectory,
state, memory, fault and conditional conversation definitions; scope, severity,
criticality, argument predicates, event dependencies/counts/field comparisons;
nullable token/cost accounting and distinct execution failure classes.

Document all fields/enums, JSON paths, serialization and event ordering, the
run_case/grade_run interfaces, and canonical retail entities, tool inputs and
outputs, permissions, integer money, transaction/idempotency/error semantics.
Provide complete valid case, run and result examples and minimal validation tests.

Acceptance: editable install succeeds; JSON round trips and rejection tests pass;
examples validate; push core and give the exact SHA to the user immediately.

## Stage 1 — retail simulation and agent interfaces

Implement isolated transactional SQLite environments, canonical snapshots,
inventory/discount/permission enforcement, idempotent writes and all eight tools.
Provide an abstract adapter, deterministic reference, defective, scripted and
extensible external adapters. Keep test fixtures under tests/core, not datasets.
Verify rollback, isolation, deterministic snapshots and idempotency; commit/push.

## Stage 2 — execution engine and tracing

Implement run_case and bounded asynchronous batches/repeats; process turns,
reset adapters, enforce time/tool/token budgets, preserve partial traces and
classify failures. Record correlated invocations, retries, independently observed
commits and monotonic events using an injectable clock. Record configuration,
seed and dataset version. Persist complete RunRecord JSON/JSONL plus SQLite index.
Verify ordering, timeout, failures, concurrency and privacy; commit/push.

## Stage 3 — chaos and multi-turn execution

Add deterministic schedules and seeded faults: HTTP 500/429, timeout, delay,
malformed JSON, temporary unavailability and commit followed by lost response.
Distinguish pre-mutation failure, commit with response and commit without response.
Support up to 20 turns, declarative restricted branches and multiple operations;
never reveal future messages or automatically repeat past constraints.
Test recovery, duplicate writes and committed mutations on lost response; commit/push.

## Stage 4 — live provider integration

Implement configurable OpenAI-compatible tool calling with structured tools,
history, usage/cost, pricing, request timeout and provider errors. Supply basic,
improved and safeguarded configurations under equivalent environment conditions.
Enforce opt-in and spending reservations; never infer unknown usage/cost as zero.
Use mock HTTP tests; all offline tests run without keys; commit/push.

## Stage 5 — CLI, verification and documentation

Provide validate-dataset and execution-only run commands for reference/LLM agents,
repeats, concurrency, seed, timeout, fault schedule, output, model and spend limit.
Add representative core smoke fixtures, offline core CI across supported Python
versions, schema and CLI checks, and installation/usage docs. Verify a clean
installation and offline batch through the CLI. Review schema/environment,
transaction/idempotency, invocation correlation, multiple operations, lost
responses, multi-turn memory, partial traces, isolation, accounting and privacy.
Publish actual execution-generated RunRecords, actual test results, limitations
and next-account integration instructions; commit/push. No grading algorithms,
golden dataset or dashboard implementation. Maintain work-summary.md and handoff.md.

## Stage 6 — Docker (after core execution engine; before distributed workers)

Use lightweight pinned Python images, non-root execution, health checks, graceful
shutdown and configurable CPU/memory limits. Supply Compose definitions for
the execution engine and optional Redis/PostgreSQL supporting services; worker
integration follows in Stage 7. No fake dashboard service. Keep native execution
and offline tests independent of all services. Include .dockerignore, caching,
persistent results and environment configuration without embedded credentials.
Document that Docker alone is not a hardened sandbox for untrusted code.
Verify image builds, tests, offline batches, valid JSONL export and persistence
after restart when Docker is available. If unavailable, document the blocker and
exact Windows Docker Desktop/Linux verification commands; never claim a tested
build. Commit/push this stage independently.

## Stage 6.1 — targeted corrections

Keep the approved architecture. Configure live RPM/TPM and bounded waiting;
reserve conservative request-specific tokens rather than always charging the
maximum input ceiling. Distinguish temporary rate limiting from permanent
spending exhaustion and add regression tests. Record effective variant, prompt
hash/version, provider configuration, token bounds, dataset fingerprint and
source revision in existing metadata fields. Hosted responses are not made
deterministic by recording a seed. Document safeguarded as a prompt-based variant.
Verify real Redis/PostgreSQL startup, health, authenticated connectivity and
persistence in Docker/CI. Correct sequential handoff instructions, rerun native
and Docker acceptance, preserve frozen contracts and commit independently.

## Stage 7A — distributed queue and storage

Introduce explicit batch/case/configuration/repetition identity and stable logical
task IDs distinct from execution-attempt UUIDs. Separate intentional batches
remain distinct. Redis distributes task references; PostgreSQL durably stores
batch/task metadata and uniquely committed logical RunRecords. Keep isolated
SQLite environments per attempt and the native RunStore. Export distributed
JSONL on demand/after batch, never rebuild it after each result. Provide a tested
offline submission, multiple-worker, persistence and export path. Commit/push.

## Stage 7B — recovery and correctness (completed prior batch)

Implement optional Redis-backed distribution with bounded concurrency,
acknowledgements, leases/recovery, bounded retries, stable task IDs and atomic
deduplication/result publication. Use PostgreSQL for shared metadata/results and
isolated SQLite for each environment. Coordinate global API quotas and budget
reservations atomically only if reliable and tested within available time.
Until then disable paid distributed execution, preserving standalone LocalGovernor
and live execution. Define at-least-once
delivery explicitly; do not claim exactly-once external side effects after crashes.
Test duplicate delivery, worker termination during execution and after PostgreSQL
commit/before Redis ACK, expired leases, concurrent recovery, stale-worker commit
attempts, temporary Redis/PostgreSQL outages, isolation, permanent failures and
retry exhaustion. A stale/duplicate worker cannot overwrite a logical result.
Document at-least-once execution; no exactly-once claim. Commit/push independently.

Use PostgreSQL server time for expiring leases and fenced heartbeats/commits.
Reclaim Redis pending entries, acknowledge completed duplicates and clean up only
terminal work. Periodically reconcile unfinished PostgreSQL tasks even when a
previously published Redis delivery vanished, with bounded republication that
excludes healthy active attempts. Persist infrastructure failure evidence,
bounded retries/backoff and explicit exhausted tasks; agent behaviour is not a
retry trigger. Upgrade Stage 7A databases through versioned migrations without
volume deletion. Include actual process termination at claim/execution and
post-commit/pre-ACK points, real dependency outages, concurrent recovery,
heartbeat retention, message loss, cleanup, migration and graceful drain tests.
Pass native and real-service CI before proceeding to 7C.

## Stage 7C — measured scalability

Benchmark equivalent reproducible offline workloads with 1, 2, 4 and optionally
8 workers. Record hardware/resources, completed logical tasks, attempts, wall
time, throughput/speedup, failures and recovery. Distinguish CPU-heavy from
simulated I/O-heavy workloads; artificial sleeps alone do not demonstrate
computational scaling. Never fabricate or extrapolate live LLM scaling.
Commit/push independently.

Repeat 1/2/4-worker measurements with identical cases/seeds/budgets. Separate
worker execution from submission/queue/database overhead. Measure connections
before considering bounded pooling. Report errors and recovery counts as well as
speedup, CPU/RAM and container limits. Stop after 7C, update summary/handoff and
await independent verification. Do not start Kubernetes, Prometheus, Grafana,
Helm or distributed paid execution in this batch. Evaluation engine, dataset and
scientific benchmarks remain the next major development priority.

The prior 7B/7C stop checkpoint was fulfilled and independently approved. The
latest user authorization permits only the Stage 8 scope below, then stop.

## Stage 8 — local Kubernetes

Proceed only when Docker and distributed workflows are sufficiently reliable.
Provide deploy/ manifests for kind or Minikube: configurable replicas,
requests/limits, probes, secrets, volumes, Redis and PostgreSQL. No fake dashboard.
Support graceful shutdown and recovery using the same distributed contracts.
Use settings suitable for a 16 GB laptop. Document workload submission, scaling,
worker termination/recovery and result retrieval. No paid cloud deployment is
required. Validate manifests and run local cluster
smoke/recovery tests where tooling is available; document remaining limitations.
Commit/push independently.

Final scope: kind only, existing worker architecture/images/CLI/recovery, one
Redis and one PostgreSQL Deployment with PVCs, ConfigMaps, Secret references,
bounded resources, health probes and graceful termination. Verify a real cluster
locally or in Actions: deploy, submit/export offline, scale one to three workers,
prove participation, force-fail a pod with confirmed active work, verify lease
recovery and unique results, demonstrate normal graceful drain separately and
persist PostgreSQL records across pod recreation. Rerun native/distributed tests.
Update README with architecture, verified recovery, measured benchmarks and
exact startup/demo/cleanup commands; update handoff, commit/push and stop.
No Helm, AWS/EKS, Kafka, Prometheus/Grafana, pooling, performance tuning,
FastAPI/microservices, paid distributed APIs or advanced autoscaling. Minimal
evaluation algorithms are the next milestone; no production-readiness claim.

## Stage 8.1 — final optional API and operational logging

Implement four typed FastAPI endpoints under agentprobe/api: POST /batches (202,
idempotent, conflict 409, invalid 422), GET /batches/{id} (authoritative lifecycle
counts, unknown 404), bounded paginated committed RunRecords (including partial
results), and readiness GET /health. Reuse frozen contracts, logical identity,
PostgreSQL/Redis/outbox and the existing worker; no schema or workflow engine.
Bound bytes, case/task counts, repetitions and page size. Accept inline cases,
never server-side paths; reject paid/provider-backed work. Sanitize errors and
bind localhost by default. FastAPI/Uvicorn stay optional, with generated Swagger.

Use stdlib JSON operational logs to stdout, allowlisting correlation/event fields
and excluding credentials, prompts, rules, payloads and exception text. Cover
submission/publication/acquisition/execution/persistence/ACK, expiry/recovery,
retry/exhaustion, worker lifecycle and API requests. No heartbeat/polling logs.
Keep operational logs separate from RunRecord traces and preserve CLI defaults.

Add focused API/logging tests and a real HTTP → Redis/PostgreSQL → worker demo,
including progress, partial/final pagination, frozen model validation, duplicates
and real dependency outages. Rerun native, Docker, distributed recovery and kind
acceptance. Optional API Docker target/profile may reuse existing services; do
not modify the proven Kubernetes worker deployment. No Kubernetes API deployment
is needed. Update README (startup, Swagger, examples, lifecycle, logs, Docker,
actual CI), summary and handoff. Commit/push independently on core, report real
tests/limitations/failures and exact demo commands, then stop for understanding.
No Java, AWS/EKS, Kafka, Helm, Prometheus/Grafana, pooling, tuning/autoscaling,
additional services/auth frameworks/frontends, graders or golden datasets.

## Final handoff requirements

Report pushed stage SHAs, actual validation and benchmark results, example
RunRecords, implemented features, limitations, contract requests and blockers.
Explain how B imports contracts and grades persisted runs without importing the
execution engine. Preserve the separate branches until integration is requested.
Update docs/core/work-summary.md and docs/core/handoff.md with exact tested SHAs,
stage status, repository responsibilities, installation/execution commands,
actual validation, Docker/distributed/Kubernetes status, benchmarks if measured,
limitations, environment requirements, contract requests, grading consumption,
next-account steps and any uncommitted/unverified work. Keep at least one actual
execution-generated compatibility RunRecord. Reserve final verification time;
stop at an independently functioning milestone rather than rushing incomplete work.
Before any external-agent/Marico integration, implement configurable trace
redaction and synthetic-data privacy checks. No such integration in this batch.
