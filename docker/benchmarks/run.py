"""Repeated offline process experiments. Writes raw observations, never predictions."""

import asyncio
import json
import os
import platform
import signal
import sqlite3
import statistics
import sys
import time
import uuid
from pathlib import Path

from agentprobe.contracts import RunConfig, UserTurn, FaultSpec
from agentprobe.distributed.models import make_tasks
from agentprobe.distributed.settings import store_from_env, queue_from_env
from agentprobe.io import load_cases
from agentprobe.provenance import fingerprint


def read(path):
    file = Path(path)
    return file.read_text().strip() if file.exists() else None


def hardware():
    cpu_lines = (read("/proc/cpuinfo") or "").splitlines()
    return {"platform": platform.platform(), "python": sys.version, "sqlite": sqlite3.sqlite_version,
            "logical_cpus": os.cpu_count(), "cpu_affinity": sorted(os.sched_getaffinity(0)),
            "cpu_model": next((line.split(":", 1)[1].strip() for line in cpu_lines if line.startswith("model name")), None),
            "meminfo": read("/proc/meminfo"), "cgroup_cpu_max": read("/sys/fs/cgroup/cpu.max"),
            "cgroup_memory_max": read("/sys/fs/cgroup/memory.max"),
            "source_revision": os.environ.get("AGENTPROBE_SOURCE_REVISION", "unknown")}


def workload(kind, dataset="/app/examples/retail_agent/smoke.json"):
    # Core execution fixture only: not a golden dataset or scientific agent benchmark.
    case = load_cases(dataset)[1].model_copy(deep=True)
    case.case_id = "infrastructure-" + kind
    case.dataset_version = "infrastructure-scaling-v1"
    case.scenario_family = "infrastructure-scaling"
    case.expected_outcome, case.trajectory_rules, case.state_invariants, case.memory_rules = {}, [], [], []
    state = case.initial_state
    base = dict(state["products"]["product-1"])
    for index in range(2, 257):
        key = f"product-{index}"
        state["products"][key] = {**base, "product_id": key, "name": f"Synthetic product {index}"}
        state["inventory"]["retailer-1"][key] = 20
    case.user_turns = [UserTurn(user_text=json.dumps({"tool": "place_order", "arguments": {
        "retailer_id": "retailer-1", "items": [{"product_id": "product-1", "quantity": 1}],
        "idempotency_key": f"operation-{turn}"}}), operation_id=f"operation-{turn}") for turn in range(12)]
    case.fault_schedule = [FaultSpec(fault_id="simulated-io", kind="delay",
        invocation_number=1, delay_ms=250)] if kind == "simulated_io" else []
    case.budgets.max_tool_calls, case.budgets.max_turns = 12, 12
    return case


async def sample(case, workers, repetitions, round_index, output):
    namespace = "benchmark-" + uuid.uuid4().hex
    os.environ["AGENTPROBE_QUEUE_NAMESPACE"] = namespace
    store, queue = store_from_env(), queue_from_env()
    directory = output / namespace
    directory.mkdir()
    config = RunConfig(agent_config_id="benchmark-reference-v1", seed=41, timeout_seconds=60)
    tasks = make_tasks(namespace, [case], config, repetitions)
    children = []
    try:
        await store.initialize()
        await queue.initialize()
        started = time.perf_counter()
        await store.submit(tasks, queue.namespace)
        submission = time.perf_counter() - started
        started = time.perf_counter()
        published = await store.publish_pending(queue, batch_id=namespace)
        publication = time.perf_counter() - started
        startup = time.perf_counter()
        for index in range(workers):
            children.append(await asyncio.create_subprocess_exec(sys.executable, str(Path(__file__).with_name("worker.py")),
                str(directory), str(index), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE))
        deadline = time.monotonic() + 30
        while not all((directory / f"ready-{i}").exists() for i in range(workers)):
            if any(child.returncode is not None for child in children) or time.monotonic() > deadline:
                raise RuntimeError("benchmark workers failed startup")
            await asyncio.sleep(.02)
        startup = time.perf_counter() - startup
        wall_start = time.perf_counter()
        (directory / "start").touch()
        deadline = time.monotonic() + 180
        while True:
            status = await store.status(namespace)
            if status["finished"]:
                break
            if any(child.returncode is not None for child in children) or time.monotonic() > deadline:
                raise RuntimeError("benchmark worker failed or timed out")
            await asyncio.sleep(.1)
        wall = time.perf_counter() - wall_start
        drain_start = time.perf_counter()
        for child in children:
            child.send_signal(signal.SIGTERM)
        for child in children:
            stdout, stderr = await asyncio.wait_for(child.communicate(), 20)
            if child.returncode != 0:
                raise RuntimeError(f"benchmark child failed: {stdout!r} {stderr!r}")
        drain = time.perf_counter() - drain_start
        async with await store.connect() as connection:
            rows = await (await connection.execute("""SELECT r.task_id,r.run_id,
                r.body->>'execution_status' AS execution_status,
                r.body#>'{metadata,benchmark}' AS timing,
                r.body#>>'{metadata,distributed,worker_id}' AS worker_id,
                (SELECT COUNT(*)::int FROM jsonb_object_keys(r.body#>'{final_state,orders}')) AS orders,
                (r.body#>>'{final_state,inventory,retailer-1,product-1}')::int AS stock,
                r.body->>'seed' AS seed FROM agentprobe_results r JOIN agentprobe_tasks t USING(task_id)
                WHERE t.batch_id=%s ORDER BY t.repetition_index""", (namespace,))).fetchall()
            interval = await (await connection.execute("""SELECT EXTRACT(EPOCH FROM
                (MAX(r.committed_at)-MIN(a.started_at)))::float AS seconds
                FROM agentprobe_results r JOIN agentprobe_attempts a USING(attempt_id)
                JOIN agentprobe_tasks t ON t.task_id=r.task_id WHERE t.batch_id=%s""", (namespace,))).fetchone()
        reports = [json.loads((directory / f"worker-{i}.json").read_text()) for i in range(workers)]
        record = {"workload": case.case_id, "round": round_index, "workers": workers, "concurrency_per_worker": 1,
                  "dataset_fingerprint": fingerprint([case.model_dump(mode="json")]),
                  "configuration_fingerprint": tasks[0].configuration_fingerprint, "base_seed": 41,
                  "status": status, "published_messages": published, "submission_seconds": submission,
                  "publication_seconds": publication, "worker_startup_seconds": startup,
                  "worker_phase_seconds": wall, "database_attempt_span_seconds": interval["seconds"],
                  "graceful_drain_seconds": drain,
                  "end_to_end_seconds": submission + publication + startup + wall + drain,
                  "throughput_tasks_per_second": status["committed_results"] / wall,
                  "agent_execution_errors": sum(row["execution_status"] != "completed" for row in rows),
                  "worker_reports": reports, "logical_results": rows}
        if (status["committed_results"] != repetitions or status["execution_attempts"] != repetitions
                or record["agent_execution_errors"] or any(row["orders"] != 12 or row["stock"] != 8 for row in rows)):
            record["valid"] = False
            raise RuntimeError("benchmark did not complete the equivalent expected workload")
        record["valid"] = True
        print(json.dumps({key: record[key] for key in ("workload", "round", "workers", "worker_phase_seconds", "throughput_tasks_per_second")}), flush=True)
        return record
    finally:
        for child in children:
            if child.returncode is None:
                child.kill()
                await child.wait()
        await queue.close()


async def main():
    output = Path("/results")
    output.mkdir(exist_ok=True)
    records = []
    observations = {"hardware": hardware(), "resource_allocations": {
        "worker_processes_shared_container": {"cpus": 4, "memory_bytes": 2147483648, "concurrency_per_worker": 1},
        "postgres": {"cpus": .5, "memory_bytes": 536870912},
        "redis": {"cpus": .5, "memory_bytes": 268435456}}, "samples": records}
    # Alternate replica order to avoid always assigning warm caches to four workers.
    orders = ((1, 2, 4), (4, 2, 1), (2, 1, 4))
    for kind in ("retail_cpu", "simulated_io"):
        case = workload(kind)
        (output / f"{kind}-case.json").write_text(case.model_dump_json(indent=2) + "\n")
        await sample(case, 1, 2, -1, output)  # Explicit excluded service/code warmup.
        for round_index, order in enumerate(orders):
            for workers in order:
                records.append(await sample(case, workers, 48, round_index, output))
                (output / "observations.json").write_text(json.dumps(observations, indent=2) + "\n")
    summary = []
    for kind in ("retail_cpu", "simulated_io"):
        baseline = statistics.median(r["worker_phase_seconds"] for r in records if r["workload"].endswith(kind) and r["workers"] == 1)
        for workers in (1, 2, 4):
            selected = [r for r in records if r["workload"].endswith(kind) and r["workers"] == workers]
            wall = statistics.median(r["worker_phase_seconds"] for r in selected)
            summary.append({"workload": kind, "workers": workers, "measurements": len(selected),
                            "median_worker_phase_seconds": wall, "median_throughput_tasks_per_second": 48 / wall,
                            "speedup_over_one_worker": baseline / wall,
                            "min_seconds": min(r["worker_phase_seconds"] for r in selected),
                            "max_seconds": max(r["worker_phase_seconds"] for r in selected)})
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
