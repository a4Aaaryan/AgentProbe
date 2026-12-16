# AgentProbe

Framework-independent execution and observable traces for tool-using agents.
Python 3.11+. Core execution is owned by Account A on `core`; Account B owns
evaluation on `evaal`. See [implementation_plan.md](implementation_plan.md).

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"
.venv/Scripts/python -m pytest
```

On POSIX use `.venv/bin/python`. Optional extras: `eval`, `dashboard`, `ml`,
`distributed`. Standalone offline execution does not require Docker or API keys.

The [shared v1 contract](docs/core/shared-contract-v1.md) defines the frozen
Account A/B interface. Complete JSON examples live in `docs/core/examples/`.
Evaluation can load `agentprobe.contracts` without importing execution code.
