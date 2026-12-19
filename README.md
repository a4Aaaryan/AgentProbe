# AgentProbe

AgentProbe runs tool-using agents in isolated retail simulations and records
auditable execution traces. Python 3.11+. Infrastructure is developed on `core`;
minimal evaluation algorithms are the next milestone. See
[implementation_plan.md](implementation_plan.md).

```mermaid
flowchart LR
    CLI[Execution CLI] --> Native[Standalone engine]
    Native --> Local[Private SQLite and local JSONL]
    CLI --> PG[(PostgreSQL tasks, attempts, results)]
    PG -->|outbox task references| Redis[(Redis Streams)]
    Redis --> Workers[Offline worker processes or pods]
    Workers --> Envs[Private SQLite per attempt]
    Workers -->|fenced result commit| PG
    PG -->|on-demand CLI export| JSONL[RunRecord JSONL]
    JSONL --> Next[Future evaluation algorithms]
```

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

Verified recovery includes PostgreSQL-time leases/heartbeats, stale-worker fencing,
duplicate delivery, abandoned attempts, Redis message loss, bounded infrastructure
retries/exhaustion, schema upgrades, graceful drain and actual process termination
before execution completion and after commit/before acknowledgement. Execution
is at least once; committed logical results are unique. Trusted Python adapters
are not a hardened sandbox. See the [handoff](docs/core/handoff.md) for CI evidence.

Three repeated offline measurements per worker count, 48 tasks per batch:

| Workload | 1 worker (tasks/s) | 2 workers | 4 workers | 4-worker speedup |
| --- | ---: | ---: | ---: | ---: |
| CPU-oriented retail execution | 4.630 | 4.472 | 3.863 | 0.834x |
| Retail + simulated I/O | 2.078 | 3.719 | 3.848 | 1.852x |

The CPU-oriented workload did not scale under the measured shared-service limits.
These results do not predict hosted LLM performance. Full resources, raw evidence
and limitations are in the [benchmark report](docs/core/scalability.md).

The minimal kind deployment uses the same distributed image and CLI, configurable
worker replicas, single-instance persistent Redis/PostgreSQL, Secret references,
probes and resource limits. With Docker, kind v0.33.0 and kubectl v1.37.0 installed:

```text
python deploy/verify_kind.py --cluster-name agentprobe-demo --keep-cluster
kind delete cluster --name agentprobe-demo
```

The real kind demonstration passed in
[CI 50495667547](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50495667547):
one-to-three-worker scaling, confirmed active-work SIGKILL/pod failure and lease
recovery, separate graceful drain, and PostgreSQL persistence across pod recreation.
All ten CI jobs passed, including existing native/container/distributed tests.
This is a local demonstration, not production readiness. Exact manual startup,
submission/export, demonstration and cleanup commands are in
[Kubernetes usage](docs/core/kubernetes.md).
