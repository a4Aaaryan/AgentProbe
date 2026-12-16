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
