# AgentProbe core implementation plan

Owner: Account A. Working branch: `core`. Account B owns `evaal` and evaluation.
This plan governs subsequent implementation. The user's branch names and added
infrastructure requirements supersede the older names/exclusions in the brief.

## Collaboration and invariants

- Work only in this isolated core checkout; never merge, force push, or edit evaal.
- Own contracts, adapters, engine, tracing, environments, chaos, storage, CLI,
  examples/retail_agent, tests/core, docs/core, core CI, package configuration,
  README, .env.example, docker/ and deploy/ and their associated core tests.
- Do not edit graders, metrics, regression, datasets, experiments, dashboard,
  tests/eval, docs/eval or eval CI. Dashboard service configuration belongs here;
  its implementation belongs to B.
- Commit and push each completed stage independently. Report Stage 0's exact SHA
  immediately: it is B's common base. Do not merge into main.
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
Add offline core CI and installation/usage docs. Verify schema/environment,
transaction/idempotency, invocation correlation, multiple operations, lost
responses, multi-turn memory, partial traces, isolation, accounting and privacy.
Publish example RunRecords, actual test results, limitations and B integration
instructions; commit/push. Evaluation/report/dashboard commands await integration.

## Stage 6 — Docker (after core execution engine; before distributed workers)

Use lightweight pinned Python images, non-root execution, health checks, graceful
shutdown and configurable CPU/memory limits. Supply Compose definitions for
workers, Redis, PostgreSQL and B's dashboard with configurable build context or
image. Keep standalone mode and offline tests independent of all services.
Document that Docker alone is not a hardened sandbox for untrusted code.
Verify image builds and offline container smoke runs when Docker is available;
report unexecuted checks honestly. Commit/push this stage independently.

## Stage 7 — distributed workers

Implement optional Redis-backed distribution with bounded concurrency,
acknowledgements, leases/recovery, bounded retries, stable task IDs and atomic
deduplication/result publication. Use PostgreSQL for shared metadata/results and
isolated SQLite for each environment. Coordinate global API quotas and budget
reservations atomically, including crashes and unknown costs. Define at-least-once
delivery explicitly; do not claim exactly-once external side effects after crashes.
Test worker termination, recovery, duplicate prevention and concurrent isolation.
Benchmark deterministic offline workloads with 1, 2, 4 and 8 real workers, recording
workload, machine, measured throughput/speedup and bottlenecks. Never invent
measurements. Commit/push separately.

## Stage 8 — local Kubernetes

Provide deploy/ manifests for kind or Minikube: configurable replicas,
requests/limits, probes, secrets, volumes, Redis, PostgreSQL and optional dashboard.
Support graceful shutdown and recovery using the same distributed contracts.
No paid cloud deployment is required. Validate manifests and run local cluster
smoke/recovery tests where tooling is available; document remaining limitations.
Commit/push independently.

## Final handoff

Report pushed stage SHAs, actual validation and benchmark results, example
RunRecords, implemented features, limitations, contract requests and blockers.
Explain how B imports contracts and grades persisted runs without importing the
execution engine. Preserve the separate branches until integration is requested.
