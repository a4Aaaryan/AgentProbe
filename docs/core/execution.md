# Native execution and portable results

These commands execute agents. Grading, task pass/fail, analytics and dashboard
commands are not implemented by the core CLI. A completed execution is not a
claim that the task was done correctly.

## Install

Python 3.11+ is required. The configured CI matrix covers Python 3.11–3.14 on
Linux and Windows. Local sprint verification uses Python 3.12 on Windows.
[Stage 5 CI run 50462631290](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50462631290)
passed all eight matrix jobs, including installation, tests, Ruff and CLI smoke.

Windows PowerShell, from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m ruff check agentprobe tests/core examples/retail_agent docs/core/generate_contract_artifacts.py
```

On Linux/macOS use `.venv/bin/python` and `.venv/bin/agentprobe`. Activation is
optional. `python -m agentprobe` is equivalent to the installed `agentprobe` command.
Installing just `.` installs core runtime dependencies; `[dev]` adds test tools.
Redis, PostgreSQL, Docker and API keys are unnecessary for native offline runs.

## Offline smoke batches

The examples below use deliberately small core smoke fixtures, not the golden
evaluation dataset. They cover inventory lookup, order/cancellation and two
independent orders. Write keys are stable across retries.

```powershell
.\.venv\Scripts\agentprobe validate-dataset examples/retail_agent/smoke.json
.\.venv\Scripts\agentprobe run --dataset examples/retail_agent/smoke.json --agent reference --repeats 2 --concurrency 2 --seed 41 --timeout 30 --output-dir runs/smoke
.\.venv\Scripts\agentprobe validate-runs runs/smoke/runs.jsonl
```

Single case with a successful order followed by a lost response:

```powershell
.\.venv\Scripts\agentprobe run --dataset examples/retail_agent/order.json --fault-schedule examples/retail_agent/lost-response.json --output-dir runs/lost-response
```

Inspect `tool_start`, `state_mutation`, `fault_injected`, `tool_end`, `retry`
and the successful retry. There should be one created order, subsequently
cancelled, and stock restored. An idempotent replay does not emit a mutation.

Datasets can be a JSON case object, an array of cases, or `.jsonl` with one case
per nonblank line. Input must match EvaluationCase v1 and the canonical retail
state; case IDs must be unique within one dataset. Unsupported tools/domains and
empty inputs fail validation before execution. Validation errors omit private
input values. `validate-runs` accepts the corresponding RunRecord formats.

## Run options

| Option | Meaning |
| --- | --- |
| `--dataset PATH` | Required case JSON/JSONL |
| `--agent reference\|llm` | Default: offline reference agent |
| `--agent-config PATH` | RunConfig JSON; omitted values use model defaults |
| `--variant basic\|improved\|safeguarded` | Live agent prompt configuration |
| `--repeats N` | Independent executions per case, default 1 |
| `--seed N` | Override config seed; repetition r uses seed + r |
| `--concurrency N` | Maximum active runs, default from RunConfig (1) |
| `--timeout SECONDS` | Per-run timeout, including tool delays |
| `--fault-schedule PATH` | FaultConfig JSON override; case faults also apply |
| `--output-dir PATH` | SQLite index and JSONL export, default `runs` |
| `--model NAME` | Provider model override |
| `--allow-paid` | Explicit live opt-in for this invocation |
| `--pricing PATH` | PricingConfig JSON with USD prices/source/date |
| `--spending-limit USD` | Shared local batch budget, including all repetitions |
| `--base-url URL` | Chat Completions-compatible endpoint base |
| `--max-input-tokens N` | Conservative per-request reservation, default 32768 |
| `--max-output-tokens N` | Maximum requested output tokens, default 512 |
| `--input-token-margin N` | Conservative framing allowance, default 512 |
| `--requests-per-minute N` | Local batch RPM limit, default 60 |
| `--tokens-per-minute N` | Local batch TPM limit, default 100000 |
| `--max-rate-wait SECONDS` | Bounded temporary quota wait, default 60 |

CLI overrides take precedence over RunConfig. A RunConfig example:

```json
{
  "schema_version": "1.0",
  "agent_config_id": "reference-small-budget",
  "seed": 42,
  "concurrency": 2,
  "timeout_seconds": 30,
  "budgets": {"max_tool_calls": 10, "max_turns": 20}
}
```

The case budget and RunConfig budget both apply; use the tighter bound. Seeds
control core fault randomness and adapter reset, not deterministic live model
output. FaultConfig files contain `schedule` and optional `random_seed`; the
checked-in lost-response file is a complete example.

Environment variables: `AGENTPROBE_OUTPUT_DIR`, `AGENTPROBE_BASE_URL` and
`AGENTPROBE_API_KEY`. Keep credentials outside configuration JSON, traces and
committed files. `.env.example` is a template; native execution does not
automatically load `.env`. See [live-providers.md](live-providers.md) for the live
adapter and cost-estimate assumptions. No live provider calls have been made
during this sprint. Only run paid work with explicit user approval and a budget.

## Persistence, shutdown and failure semantics

Each result is committed to `index.sqlite` and exported to `runs.jsonl` before
the worker takes another case. Runs use separate environment databases; the
SQLite index is distinct from the isolated simulation databases. Reusing an
output directory preserves previous runs and adds new unique run IDs.

Use one CLI writer per output directory. SQLite indexing is transactional, but
the JSONL export is designed for one process. Stage 7 provides shared storage.
If export fails after SQLite commit, the CLI exits with an error; the next
invocation regenerates JSONL from the durable index. Back up the index too.

SIGINT/Ctrl+C or POSIX SIGTERM requests a drain: stop starting jobs, finish and
persist active runs up to their configured timeouts, then exit 130. Unstarted
jobs are not executed or represented as completed records. Set the container
stop grace period longer than the per-run timeout plus persistence overhead.
An OS hard kill cannot preserve an in-flight standalone trace. Windows
TerminateProcess is a hard kill, unlike Ctrl+C or POSIX SIGTERM.

Timeouts require cooperative asynchronous adapters. Blocking Python code or
adapters suppressing cancellation indefinitely can stall the process. Trusted
adapters must await all tool/model work and must not reuse one mutable adapter
instance concurrently. The batch runner creates fresh instances automatically.

Exit codes: 0 means every started execution completed normally; 1 means records
were saved but at least one execution failed/timed out/exhausted its budget;
2 means invalid input, missing live authorization or execution/persistence
setup failure; 130 means shutdown requested. A zero exit code says nothing about
the grader's eventual result.

## Consuming results in the grading engine

The next account can import only contracts and read portable records:

```python
import json
from agentprobe.contracts import EvaluationCase, RunRecord

with open("examples/retail_agent/smoke.json", encoding="utf-8") as source:
    cases = {c.case_id: c for c in map(EvaluationCase.model_validate, json.load(source))}
with open("runs/smoke/runs.jsonl", encoding="utf-8") as records:
    for line in records:
        if line.strip():
            run = RunRecord.model_validate_json(line)
            case = cases[run.case_id]
            # result = grade_run(case, run)  # next account implements this
```

Keep both cases and RunRecords evaluator-private. The actual execution-generated
compatibility artifact is `docs/core/examples/executed-run.json`; its source case
is `smoke-two-orders` in `examples/retail_agent/smoke.json`. It was produced by
the engine, not hand-authored as a successful run.
