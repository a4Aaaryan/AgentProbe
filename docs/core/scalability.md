# Offline infrastructure scalability experiments (Stage 7C)

Measurement is in progress. This file describes the committed method; measured
results will be added after real-service CI finishes. No predicted speedup is
presented as evidence. Stage 7B passed all nine jobs in CI 50486297411 before
these experiments were implemented.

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

Connection pooling has not been introduced. Connection observations and scaling
limits will inform whether a future bounded pool is justified. No Kubernetes,
Prometheus, Grafana, Helm or paid distributed APIs are part of this batch.
