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
