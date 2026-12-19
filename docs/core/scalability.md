# Offline infrastructure scalability experiments (Stage 7C)

Completed on 19 December 2026. Additional processes did not improve the
CPU-oriented retail workload under the measured service limits: four workers
achieved 0.83x the one-worker throughput. The separately labelled simulated-I/O
workload achieved 1.85x. These are infrastructure observations, not agent quality
scores or predictions for live LLM execution.

Source: `42001773d666b6ed998487aaed85f19123e3d520`;
[CI 50488251333](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50488251333)
passed all nine jobs, including the actual experiments and unchanged native,
Docker and recovery acceptance. Stage 7B passed all nine jobs in CI 50486297411
before the experiment was implemented.

## Measured results

Each row summarizes three batches of 48 equivalent tasks. All eighteen measured
batches finished: **864 committed logical results, 864 execution attempts, zero
agent execution errors, zero exhausted tasks and zero recovered attempts**.
All configured worker processes executed tasks in every sample. Four warmup
tasks were excluded. Recovery correctness is covered separately by the Stage 7B
failure tests; these throughput experiments did not inject process termination.

| Workload | Processes | Median worker wall (s) | Observed range (s) | Tasks/s | Speedup |
| --- | ---: | ---: | ---: | ---: | ---: |
| Retail CPU-oriented | 1 | 10.367 | 10.169–10.693 | 4.630 | 1.000x |
| Retail CPU-oriented | 2 | 10.735 | 10.640–10.759 | 4.472 | 0.966x |
| Retail CPU-oriented | 4 | 12.427 | 11.896–12.631 | 3.863 | 0.834x |
| Simulated I/O + retail | 1 | 23.098 | 23.056–23.317 | 2.078 | 1.000x |
| Simulated I/O + retail | 2 | 12.907 | 12.358–13.632 | 3.719 | 1.790x |
| Simulated I/O + retail | 4 | 12.475 | 12.343–12.739 | 3.848 | 1.852x |

Host: four visible logical CPUs, AMD EPYC 7763, approximately 15.61 GiB RAM,
Linux x86_64 on the GitHub Actions runner. Image runtime: Python 3.12.12,
SQLite 3.40.1. All worker processes shared four CPUs/2 GiB; PostgreSQL had
0.5 CPU/512 MiB and Redis 0.5 CPU/256 MiB. Actual Docker inspection and cgroup
values match those allocations. There was one execution slot per process.

### Execution and overhead

The following are means per attempt across each row's 144 results, except
connection establishment, which is the mean per connection. Claim and commit
include connection establishment; their overlapping sums must not be added to
engine time or used as a causal decomposition of batch wall time.

| Workload | Processes | Engine wall (ms) | Engine CPU (ms) | Connect (ms/connection) | Claim (ms) | Commit (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Retail CPU-oriented | 1 | 83.72 | 83.65 | 11.20 | 21.47 | 106.69 |
| Retail CPU-oriented | 2 | 91.20 | 91.02 | 29.92 | 80.87 | 262.30 |
| Retail CPU-oriented | 4 | 96.17 | 91.92 | 83.33 | 226.21 | 655.16 |
| Simulated I/O + retail | 1 | 334.56 | 85.33 | 10.32 | 26.56 | 116.28 |
| Simulated I/O + retail | 2 | 340.98 | 91.66 | 16.59 | 39.93 | 146.87 |
| Simulated I/O + retail | 4 | 354.10 | 100.72 | 74.62 | 172.65 | 475.27 |

| Workload | Processes | Submit (s) | Publish (s) | Process startup (s) | End-to-end (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Retail CPU-oriented | 1 | 0.203 | 1.051 | 0.710 | 12.678 |
| Retail CPU-oriented | 2 | 0.198 | 1.034 | 0.711 | 12.886 |
| Retail CPU-oriented | 4 | 0.195 | 1.041 | 1.165 | 14.966 |
| Simulated I/O + retail | 1 | 0.199 | 1.091 | 0.709 | 25.404 |
| Simulated I/O + retail | 2 | 0.202 | 1.082 | 0.731 | 15.242 |
| Simulated I/O + retail | 4 | 0.196 | 1.083 | 1.165 | 15.099 |

These phase columns are independent medians; their sum need not equal the
median end-to-end time. PostgreSQL's first-attempt/last-commit spans and the full
Redis operation counters are in the raw evidence.

Connection setup is material: the CPU-oriented family established 315, 339 and
411 connections across the three measurements at 1, 2 and 4 processes. Aggregate
connection time per task increased from 24.5 ms to 237.8 ms; parallel sums are
not wall-time percentages. Commit latency grew substantially with replicas,
while engine CPU time changed much less. This is consistent with shared-service
and connection pressure under the fixed half-CPU PostgreSQL allocation. The
experiment did not measure server CPU saturation/throttling or compare service
quotas, so it cannot establish that connection setup is the sole bottleneck.

No connection pool was added. The baseline isolates existing behavior; these
observations identify connection reuse as a candidate, without a measured pooled
comparison or pool-specific outage tests. A future bounded pool would need that
validation and must not be assumed to reproduce a particular speedup. The
evaluation engine, dataset and scientific agent benchmarks remain the next major
priority rather than further infrastructure tuning in this batch.

The delay family improves because waits overlap, then levels off near the same
shared-service throughput. It does not prove computational scaling. More
processes worsened the CPU-oriented result, so no general "linear scaling" claim
is supported. Results apply to this synthetic workload, resource allocation and
shared CI host; three repetitions are limited evidence, and hosted LLM quotas,
costs, network delays and model behavior are outside the experiment.

## Evidence and independent checks

The downloaded
[artifact](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50488251333/artifacts/17309837342)
is `distributed-scalability-evidence`, SHA-256
`892c5cd7b9a56cc2d320c7e3272efc3a29d09fe9d89cba3414928b31daf84849`.
Its digest matched locally. Logical identities and configuration fingerprints
were independently rebuilt from the full cases and fixed RunConfig; all seeds,
unique results/attempts, process participation, final order/stock counts and
median/speedup arithmetic were verified. Committed evidence avoids dependence
on artifact retention:

- [Raw observations](benchmarks/observations.json), including all 864 result IDs,
  seeds, execution timings and worker/service operation measurements.
- [Measured summary](benchmarks/summary.json) and
  [independently recomputed diagnostics](benchmarks/verified-analysis.json).
- [Actual Docker allocations](benchmarks/docker-allocations.json), plus complete
  [retail](benchmarks/retail_cpu-case.json) and
  [simulated-I/O](benchmarks/simulated_io-case.json) core fixtures.

## Reproduction method

Run `python docker/benchmark_distributed.py` on a Docker/Compose host. CI runs it
when the core commit message includes `[benchmark]`, or when the manual workflow's
`run_benchmarks` input is true. No paid services or live models are used.

The experiment runs the unchanged offline execution engine and recovered worker
path against authenticated Redis/PostgreSQL. Each measured batch has 48 logical
tasks (one case, 48 repetitions), base seed 41, 60-second execution timeout,
one concurrent attempt per process and a distinct explicit batch identity.
Each case has 256 synthetic retail products and twelve independent order writes
with full observed state snapshots. Per attempt, twelve orders and stock eight
are checked in durable results. These are core infrastructure fixtures, not the
project's golden dataset, evaluation algorithms or scientific agent benchmarks.

Two workload families use the same retail operations:

- `retail_cpu`: JSON copying/validation/serialization, transactional SQLite writes
  and full traces, with no injected delay. This is representative CPU-oriented
  execution plus real queue/database storage; it is not a pure CPU microbenchmark.
- `simulated_io`: identical operations plus one explicitly injected 250 ms async
  tool delay per task. This simulates I/O waiting. Its speedup cannot establish
  computational scaling or live LLM performance.

For each family, two tasks warm the services/code and are excluded from results.
Three measured rounds use worker orders 1/2/4, 4/2/1 and 2/1/4, avoiding a fixed
advantage from cache warming. Processes start behind a ready barrier. Worker-phase
wall time starts at barrier release and ends when PostgreSQL reports all tasks
terminal, including up to a 100 ms polling interval. Startup, submit, outbox
publication and graceful drain times are separate. End-to-end time sums those
phases and excludes image/service startup, fixture construction and post-run
report extraction. PostgreSQL also supplies first-attempt to last-commit duration.

RunRecord metadata measures actual engine wall time and process CPU time. Worker
reports measure claim/commit/renew/reconcile, connection establishment and Redis
receive/reclaim/ACK/cleanup times. These overlapping sums are diagnostic, not
disjoint phases: connection time is included in claim/commit; queue reads include
idle blocking and drain. Do not add them together or subtract their sums from
wall time. Controller status polling and instrumentation remain part of this
measurement setup.

CPU/RAM/model/affinity, Python/SQLite versions, actual cgroup limits and Docker
allocations are recorded. All worker processes share a four-CPU, 2 GiB container;
the host may offer fewer CPUs. PostgreSQL is capped at 0.5 CPU/512 MiB and Redis
at 0.5 CPU/256 MiB. Shared service limits remain identical across measurements.
This setup tests process scaling with fixed total worker resources; it does not
give each additional process another independent four-CPU allocation.

Evidence consists of `observations.json`, `summary.json`, `docker-allocations.json`
and the two full case JSON files, uploaded as `distributed-scalability-evidence`.
Observations retain each result's logical ID, attempt/run ID, seed, worker, status,
validated final order/stock counts and engine timing, plus sample counts and
operation metrics. Median speedup is one-worker median wall divided by N-worker
median wall, using equivalent task counts. Min/max across three measurements
show observed variation; three repetitions do not establish a general confidence
interval. Eight workers are optional and not included in this resource-limited run.

Connection pooling has not been introduced. No Kubernetes,
Prometheus, Grafana, Helm or paid distributed APIs are part of this batch.
