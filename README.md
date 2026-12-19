# AgentProbe

Framework-independent execution and observable traces for tool-using agents.
Python 3.11+. Infrastructure is developed on `core`; the next account continues
sequentially with evaluation. See [implementation_plan.md](implementation_plan.md).

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"
.venv/Scripts/python -m pytest
.venv/Scripts/agentprobe validate-dataset examples/retail_agent/smoke.json
.venv/Scripts/agentprobe run --dataset examples/retail_agent/smoke.json --repeats 2 --concurrency 2 --output-dir runs/smoke
.venv/Scripts/agentprobe validate-runs runs/smoke/runs.jsonl
```

On POSIX use `.venv/bin/python`. Optional extras: `eval`, `dashboard`, `ml`,
`distributed`. Standalone offline execution does not require Docker or API keys.

The [shared v1 contract](docs/core/shared-contract-v1.md) defines the frozen
Account A/B interface. Complete JSON examples live in `docs/core/examples/`.
Evaluation can load `agentprobe.contracts` without importing execution code.

See [native execution](docs/core/execution.md) for configuration, faults, exit
codes, shutdown and result consumption. These commands execute agents; grading
and dashboard functionality are left to the next account.

Docker/Compose configuration and exact acceptance commands are in
[Docker usage](docs/core/docker.md). Docker was unavailable during local sprint
verification; the [Stage 6 CI run](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50463153717)
built both images and passed container tests, non-root execution, offline batches
and persistent-result checks.

Optional offline distribution uses Redis Streams and PostgreSQL; see
[distributed queue/storage](docs/core/distributed.md). Logical results are unique
and exportable on demand. PostgreSQL leases, fenced recovery, bounded retries and
schema upgrades are covered by real-service/process-termination tests. The
[offline scalability experiments](docs/core/scalability.md) use repeated equivalent
workloads; paid distributed execution is disabled.
