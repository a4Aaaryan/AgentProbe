# Core delivery log

## Stage 0

- Installable package with core, eval, dashboard, ML, dev and distributed extras.
- Shared Pydantic v1 wire contracts, generated schemas and complete JSON examples.
- Retail state/tool contract and explicit evaluator-private execution boundary.
- Validation: editable install succeeded on Python 3.12; 13 tests passed;
  Ruff and git diff whitespace checks passed.
- The remote repository was empty; the first commit on core is the shared base.
- No grader, dataset, analytics or dashboard implementation has been created.

## Stage 1

- Retail simulator with transactional SQLite, strict tool inputs, permissions,
  canonical snapshots, inventory/discount checks and idempotent writes.
- Reference, scripted, deliberately defective and extensible external adapters.
- Validation: 19 offline tests passed, including isolation, rollback, replay,
  cancellation, invalid stock and bool-as-quantity rejection.

## Stage 2

- Async run_case, bounded batch concurrency/repeats, fresh adapters/environments,
  effective case/run budgets, timeouts and failure classification.
- Monotonic correlated events and committed mutation snapshots; injectable clock.
- Complete RunRecord SQLite indexing and atomic replayable JSONL exports.
- Validation: 25 offline tests passed, including partial timeout traces, write
  preservation on budget exhaustion, concurrent isolation and privacy sentinels.

## Stage 3

- Seeded/scheduled tool faults and local mock HTTP faults; post-commit lost
  responses preserve independent mutation events and stable retry correlation.
- Restricted JSON-path state branches reveal only the selected current turn.
- Validation: 35 offline tests passed, including all pre-dispatch failures,
  cancelled delays, lost-response retry deduplication and multiple operations.

## Stage 4

- HTTPX Chat Completions-compatible adapter with tool dispatch/history, prompt
  variants, usage/pricing, conservative budget reservations and request limits.
- Explicit opt-in, pricing and budget required; credentials/reasoning not persisted.
- Validation: 42 offline tests passed using mock HTTP only. No live paid calls.
- Provider compatibility and budget-estimate assumptions documented separately.

## Stage 5

- Installed execution CLI: case/RunRecord validation, single/batch runs,
  agent configuration, repetition/seed/concurrency, fault files, timeouts,
  local batch spend limits and incremental durable SQLite/JSONL output.
- Three offline execution smoke cases and an actual engine-generated RunRecord
  (`docs/core/examples/executed-run.json`), with grading consumption instructions.
- Core CI configured for Python 3.11–3.14 on Linux/Windows: install, Ruff,
  schema/model checks, offline integration tests and installed CLI smoke runs.
  Remote CI results have not been inspected or claimed.
- Engine review fixed adapter timeouts misclassified as deadlines, swallowed
  infrastructure errors and cancellation-suppressed deadline success. Added
  bounded batch workers, per-result persistence and cooperative shutdown/drain.
- JSONL exports now fsync a unique temporary file and retry brief permission
  failures. Tests verify durable recovery if export fails after SQLite commit.
- One early CLI smoke run hit an unclassified persistence error; a repeat and a
  36-run diagnostic batch succeeded. The original cause was not reproduced.
- Validation before commit: 60 passed, 1 POSIX-only test skipped on Windows;
  Ruff passed; six-run installed CLI batch and JSONL validation passed.
- Fresh checkout of `8a7fb19ce4df54abd989506ff332af5a5760aeed` installed as a
  wheel in a clean virtual environment: 60 passed, 1 skipped; Ruff and six-run
  installed CLI batch/validation passed outside the source checkout.
- GitHub Actions run 50462631290 succeeded across all eight Python 3.11–3.14
  Linux/Windows matrix jobs, including package install, tests, Ruff and CLI smoke.

## Stage 6

- Digest-pinned slim Python multi-stage image, non-root runtime, hash-locked
  dependency closure, BuildKit caching, allowlisted context and separate test target.
- Compose offline engine with persistent results, resource controls and drain
  grace period. Redis/PostgreSQL declarations are optional supporting services;
  no fake dashboard or distributed integration is included.
- Ignored local PostgreSQL secret generator, real Docker acceptance script,
  container CI job and Windows/Linux usage/verification commands.
- Local checks: 60 passed, 1 skipped; Ruff/pip check passed; Compose YAML parsed;
  native wheel built with pinned builder; Linux CPython 3.12 binary dependencies
  downloaded and validated against the lock hashes.
- Docker CLI is absent locally. The acceptance script reports BLOCKED; no local
  image build, container tests, Compose runtime, supporting-service startup or
  volume recreation check is claimed.
- Remote GitHub Actions run 50463153717 succeeded at
  `64bf25101b4abca0670d9f9bcfe9a2e8d4595a77`. Its docker-smoke job built both
  images, passed 61 container tests, verified UID 10001, completed/validated six
  records and confirmed twelve unique completed records after container recreation.
  All eight native matrix jobs also passed. Supporting Redis/PostgreSQL startup
  was not exercised. Stages 7 and 8 remain unstarted.

## Stage 6.1

- Configurable RPM/TPM and bounded lock-free rate waiting. Request-specific
  reservations reconcile actual tokens. Rate pressure/429 is separate from spend.
- Metadata records effective variant/prompt hash/version, safe provider config,
  token/rate bounds, dataset/case fingerprint and source identity. Safeguarded
  is prompt-only; recording a seed does not reproduce hosted responses.
- Service acceptance adds real startup/health, authentication, rejected
  unauthenticated access and persistent values after container recreation.
- Sequential handoff inherits latest tested core, not the historical Stage 0.
- Before commit: 67 native tests passed, 1 skipped; Ruff passed. Container and
  supporting-service results are recorded after CI completes.
- CI run 50474396981 at 2e528cb6cffa9f1bd97f826cc44941095bd590ea passed all
  nine jobs, including real authenticated Redis/PostgreSQL startup, health and
  persistence after recreation. The checks found/fixed unreadable Redis ACLs
  and default PostgreSQL loopback trust; host auth is now explicit SCRAM.
- Final accounting regression keeps aggregate cost/usage unknown after a sent
  request receives 429. Native suite: 68 passed, 1 skipped; Ruff passed.
- Final Stage 6.1 checkpoint e7d4438ac5d8939058fc71d6a5cab0b6e5457c0d passed
  all nine jobs in CI 50474610166: 69 container tests plus authenticated service
  health/connectivity/recreation persistence and the eight native matrix jobs.

## Stage 7A

- Stable batch/case/configuration/repetition logical identities, separate attempt
  UUIDs, PostgreSQL unique immutable results, durable submission outbox and Redis
  Streams task references. Independent offline reference workers use isolated
  SQLite environments; shared storage never uses the local RunStore.
- Optional CLI/image/profile for submit/init/publish/worker/status/export.
  Exports stream from durable PostgreSQL on demand, never after every result.
- Paid/provider-backed distributed tasks rejected. Lease expiry, automated
  abandoned-task recovery, execution retries and the full failure matrix remain 7B.
- Local before service CI: 74 passed, 6 skipped (five service tests and POSIX
  shutdown); Ruff/pip check passed. Real service/independent-container outcomes
  are recorded after the Stage 7A CI run, not inferred from local mocks.
- Stage 7A checkpoint c538281f3d5d8598652dfa172db26f26e98af485 passed all nine
  jobs in CI 50475982882. The real distributed acceptance step succeeded: service
  integration suite, two independent workers, twelve unique logical results and
  attempts, duplicate submission and on-demand validated JSONL export. Actual
  records/status are uploaded as distributed-execution-evidence (artifact 17305425873).
  No recovery/scaling benchmark is claimed. Stop before Stage 7B.
- Retrieved logs: 75 passed / 5 skipped in the standard Linux image; 11 passed
  in the explicit distributed suite. Downloaded artifact SHA-256 matched GitHub;
  all twelve exported records validated locally and showed two executing worker
  slots. One actual export is docs/core/examples/distributed-run.json.

## Stage 7B

- Preserved the approved architecture and frozen evaluator contracts. Added
  transactional schema 1-to-2 migration, PostgreSQL-time leases and heartbeats,
  generation/UUID fencing, concurrent abandoned-task recovery, Redis pending
  reclaim, bounded republication after Redis data loss, terminal-only stream
  cleanup and bounded infrastructure retries with explicit exhaustion/evidence.
- CI 50486029069 at bd68b81ac3b1d6557e4f8e4cea10d39f607d7d9b passed real
  container/service acceptance: 76 standard container tests (18 service skips),
  25 distributed tests including three actual process kills, and two independent
  worker containers committing twelve unique logical records. One existing
  Windows rate-cancellation test failed on floating-point timing; its clock and
  wait coordination are now deterministic. No completed execution code rewrite.
- Final native checks: 75 passed / 20 skipped, Ruff and dependency checks pass.
  The additional infrastructure RunRecord evidence regression awaits the next
  real-service CI run. Stage 7C starts only after the final 7B workflow is green.
- Final Stage 7B checkpoint 50c0afb96cfd71537dec589cdf1bcae3ad16061a passed
  all nine jobs in CI 50486297411: 76 standard container tests, 26 distributed
  tests, authenticated service persistence and independent-container acceptance.

## Stage 7C

- Committed the repeated 1/2/4-process offline measurement harness independently
  at 9d879776226dcb8670f0c687c025cd4ca87bc4af, after Stage 7B passed. Native
  workload smoke verified twelve orders and final stock eight for both actual
  retail execution and the separately labelled simulated-I/O workload.
- First benchmark CI 50487255814 passed all native and recovery/container steps;
  warmup executed, then report extraction failed because the SQL query treated
  the canonical orders map as an array. Corrected extraction to count object keys.
  No scaling result is claimed from this failed experiment.
- Corrected measured implementation 42001773d666b6ed998487aaed85f19123e3d520
  passed all nine jobs in CI 50488251333: 76 container tests, 26 distributed tests,
  authenticated persistence, independent worker acceptance and repeated benchmark.
- Eighteen equivalent 48-task samples: 864 unique logical results/attempts, no
  execution errors, exhaustion or recovery. All configured processes participated.
  Median 1/2/4-worker throughput: CPU-oriented 4.630/4.472/3.863 tasks/s
  (1.000/0.966/0.834x); simulated I/O 2.078/3.719/3.848 (1.000/1.790/1.852x).
  CPU execution did not scale under the measured shared service limits. No pool
  was added; connection overhead is measured and causality/limits documented.
- Downloaded artifact 17309837342 matched published SHA-256
  892c5cd7b9a56cc2d320c7e3272efc3a29d09fe9d89cba3414928b31daf84849.
  Independently rebuilt task/configuration identities and seeds, validated counts,
  process participation and final states, and recomputed medians/speedup. Raw
  evidence and the report are committed under docs/core/benchmarks and scalability.md.
  Paused after Stage 7C for independent verification. Kubernetes not started.

## Stage 8

- User independently approved Stages 7B/7C at fc60f3d and authorized only a
  minimal kind deployment, then stop. Added single-instance Redis/PostgreSQL
  Deployments/PVCs, configurable worker replicas, ConfigMaps/Secret references,
  authenticated probes, resource bounds and CLI submission/export utility pod.
- Existing execution/recovery architecture preserved. Optional worker-id CLI
  flag supplies pod identity for active-owner verification; UUID defaults and
  frozen contracts remain unchanged. No pooling or new service layer.
- Actual cluster acceptance script and CI job cover one-to-three-worker scaling,
  real SIGKILL exit 137, active-work pod failure/recovery, unique logical results,
  persistent results across database pod recreation, container restart and
  separate active-work graceful drain. CI results remain pending, not inferred
  from YAML parsing. Local native checks: 75 passed / 20 skipped; Ruff passed.
- Stage 8 implementation b209d9cdbf71452aa1faa19c48679e444284adfa passed all
  ten jobs in CI 50495667547. Existing Docker checks: 76 standard container tests
  and 26 distributed tests, plus authenticated persistence and worker acceptance.
  Real kind v0.33.0 / Kubernetes v1.37.0 deployment passed all assertions:
  six initial one-worker results; actual exit-137 container restart in the same
  pod; scaling to three active owners; forced active-work SIGKILL/pod removal and
  generation-2 recovery (12 results / 13 attempts, three contributors); same-PVC
  database pod recreation with byte-identical validated export; normal active-work
  deletion draining its original attempt without retry in 11.94 seconds. Cluster
  deleted after evidence capture.
- Artifact 17312559167 ZIP digest matched
  f49ffe07f6c337196b78fbb6748adc20aa99f6cb91e35c0b8d13efca1d4e7ca4.
  Locally validated all twelve frozen RunRecords, owner/restart/abandonment data,
  generation fencing, unique IDs, body fingerprints, persistence and drain.
  Committed raw kind evidence and a real recovered record; README, manual
  startup/demo/cleanup documentation and handoff updated. Stopped after Stage 8;
  minimal evaluation algorithms remain the next milestone. No production claim.

## Stage 8.1

- Stage 8 passed independent review at 226c9b0. Authorized final infrastructure
  scope adds an optional four-endpoint trusted-local FastAPI interface and stdlib
  JSON operational logs, reusing frozen contracts and existing store/outbox/
  worker/task identity. No database schema or Kubernetes worker redesign.
- Added bounded inline submissions and result pages, explicit lifecycle counts,
  safe HTTP errors, dependency readiness, idempotency/conflict handling, durable
  accepted publication deferral and rejection of paid/provider-backed execution.
  Logger allowlists metadata/correlation and excludes exception text/payloads;
  CLI output stays unchanged unless operational logging is explicitly enabled.
- Initial implementation ed326254c7cd1077101ec7b2bb4a1d96ee2b9502 pushed for
  full native/Docker/distributed/kind and real HTTP verification. Local tests
  with API extras: 95 passed / 20 skipped; 20 focused API/log tests passed.
  Ruff/pip check passed.
- CI 50511321916 passed all ten jobs at ed32625: native matrix, 78 standard
  container tests, 26 distributed/recovery tests, 20 focused API/log tests, real
  HTTP experiment, authenticated service persistence and actual kind acceptance.
  HTTP observed pending/running/partial/completed states, pagination and six
  unique logical results in six attempts despite duplicate submission. Redis
  outage produced safe readiness 503 and durable deferred 202, then one recovered
  result/attempt. PostgreSQL outage returned safe 503 and retained prior results
  after restart. Kind rerun passed three-worker scaling, forced active-work
  recovery, container restart, persistent export and separate graceful drain.
- Downloaded API artifact 17319705003 matched SHA-256
  b8f27dd08f9ad132283d981c903b8cbe44496bfd56c95933e851be1b94322dc7.
  Independently checked all six frozen RunRecords and 152 actual operational
  events for unique identities, execution/persist/ACK and request/batch
  correlation. Acceptance confirmed generated credentials/private-rule sentinel
  absent from logs. Committed evidence, an actual run and safe logs accompany
  final README/API documentation, work summary, implementation plan and handoff.
  No unresolved failing checks; one upstream TestClient deprecation warning.
  Stopped after Stage 8.1 for project understanding. Infrastructure architecture
  frozen; further implementation requires explicit user authorization.
