"""Real localhost HTTP + Redis + PostgreSQL + existing worker acceptance."""

import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if not shutil.which("docker"):
        print("BLOCKED: Docker is unavailable; use the real API CI acceptance step.", file=sys.stderr)
        return 2
    project = "agentprobe-api-" + uuid.uuid4().hex[:10]
    directory = ROOT / "runs" / project
    directory.mkdir(parents=True, mode=0o700)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    environment = {**os.environ, "AGENTPROBE_API_PORT": str(port), "AGENTPROBE_QUEUE_NAMESPACE": "api-acceptance",
                   "AGENTPROBE_SOURCE_REVISION": revision, "AGENTPROBE_LOG_JSON": "1"}
    sensitive = ["PRIVATE_EVALUATION_RULE_SENTINEL"]
    for name in ("postgres", "redis"):
        path = directory / "secrets" / f"{name}_password"
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        value = secrets.token_urlsafe(32)
        sensitive.append(value)
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o444), "w") as output:
            output.write(value)
        path.chmod(0o444)
        environment[f"AGENTPROBE_{name.upper()}_PASSWORD_FILE"] = str(path)
    compose = ["docker", "compose", "-p", project, "-f", "docker/compose.yaml", "--profile", "distributed", "--profile", "api"]
    evidence = {"source_revision": revision, "passed": False}

    def run(arguments, capture=False):
        print("+ " + " ".join(arguments), flush=True)
        return subprocess.run(arguments, cwd=ROOT, env=environment, text=True, check=True,
                              stdout=subprocess.PIPE if capture else None).stdout

    def request(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        http_request = urllib.request.Request(f"http://127.0.0.1:{port}" + path, data=data, method=method,
                                              headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(http_request, timeout=30) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def wait_complete(batch):
        history = []
        deadline = time.monotonic() + 90
        partial = False
        while time.monotonic() < deadline:
            code, value = request("GET", "/batches/" + batch)
            if code != 200:
                raise RuntimeError("Unexpected status during API progress polling")
            history.append(value)
            if 0 < value["committed_results"] < value["total_logical_tasks"]:
                page_code, page = request("GET", f"/batches/{batch}/results?limit=2")
                if page_code != 200 or not page["items"]:
                    raise RuntimeError("Missing partial committed results")
                partial = True
            if value["batch_complete"]:
                return history, partial
            time.sleep(.3)
        raise RuntimeError("API batch did not finish")

    try:
        run(compose + ["build", "worker", "api"])
        run(["docker", "build", "-f", "docker/Dockerfile", "--target", "api-test", "--build-arg",
             "SOURCE_REVISION=" + revision, "-t", "agentprobe:api-test", "."])
        run(["docker", "run", "--rm", "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=128m,mode=1777", "agentprobe:api-test"])
        run(compose + ["up", "-d", "--wait", "--wait-timeout", "150", "redis", "postgres", "api"])
        assert request("GET", "/health") == (200, {"ready": True, "application": "ready", "postgres": True, "redis": True})
        cases = json.loads((ROOT / "examples/retail_agent/smoke.json").read_text())[:2]
        for case in cases:
            case["fault_schedule"] = [{"fault_id": "observe-progress", "kind": "delay", "invocation_number": 1, "delay_ms": 2000}]
            case["expected_outcome"] = {"private_rule": sensitive[0]}
        batch = project + "-batch"
        body = {"batch_id": batch, "cases": cases, "repetitions": 3}
        code, accepted = request("POST", "/batches", body)
        assert code == 202 and accepted["total_logical_tasks"] == 6
        assert not accepted["publication_pending"]
        duplicate_code, duplicate = request("POST", "/batches", body)
        assert duplicate_code == 202 and duplicate["published_messages"] == 0
        assert request("POST", "/batches", {**body, "config": {"agent_config_id": "different"}})[0] == 409
        assert request("POST", "/batches", {**body, "config": {"agent_config_id": "paid", "allow_paid": True}})[0] == 422
        assert request("GET", "/batches/unknown-batch")[0] == 404
        assert request("GET", "/batches/unknown-batch/results")[0] == 404
        pending = request("GET", "/batches/" + batch)[1]
        assert pending["pending"] == 6 and pending["running"] == pending["execution_attempts"] == 0
        assert request("GET", f"/batches/{batch}/results")[1]["items"] == []
        run(compose + ["up", "-d", "worker"])
        history, saw_partial = wait_complete(batch)
        assert saw_partial and any(value["running"] > 0 for value in history)
        records, cursor = [], None
        while True:
            path = f"/batches/{batch}/results?limit=2" + ("&cursor=" + cursor if cursor else "")
            code, page = request("GET", path)
            assert code == 200 and page["batch_complete"] and len(page["items"]) <= 2
            records.extend(page["items"])
            cursor = page["next_cursor"]
            if cursor is None:
                break
            assert len(records) <= 6
        assert len(records) == len({record["run_id"] for record in records}) == 6
        assert len({record["metadata"]["distributed"]["logical_task_id"] for record in records}) == 6
        assert all(record["execution_status"] == "completed" for record in records)
        (directory / "actual-runs.jsonl").write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
        # Validate frozen models inside the existing worker image, using the HTTP response bytes.
        validation = """import sys
from agentprobe.contracts import RunRecord
rows=[RunRecord.model_validate_json(line) for line in sys.stdin if line.strip()]
assert len(rows)==6 and all(r.run_id==r.metadata['distributed']['attempt_id'] for r in rows)
print('PASS: six HTTP RunRecords validated against frozen contracts')
"""
        subprocess.run(compose + ["run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "worker", "-c", validation],
                       cwd=ROOT, env=environment, input=(directory / "actual-runs.jsonl").read_text(), text=True, check=True)
        assert request("POST", "/batches", body)[0] == 202
        final = request("GET", "/batches/" + batch)[1]
        assert final["total_logical_tasks"] == final["committed_results"] == final["execution_attempts"] == 6
        assert final["infrastructure_failures"] == final["exhausted"] == 0
        evidence.update(accepted=accepted, duplicate=duplicate, pending=pending, progress=history,
                        partial_results_observed=saw_partial, completed=final, result_run_ids=[r["run_id"] for r in records])
        print("PASS: real HTTP submission, pending/running/partial/completed progress, pagination and duplicate protection", flush=True)

        run(compose + ["stop", "worker", "redis"])
        code, health = request("GET", "/health")
        assert code == 503 and not health["redis"] and health["postgres"]
        deferred_body = {"batch_id": project + "-deferred", "cases": [cases[0]]}
        code, deferred = request("POST", "/batches", deferred_body)
        assert code == 202 and deferred["publication_pending"] and deferred["published_messages"] is None
        run(compose + ["up", "-d", "--wait", "--wait-timeout", "90", "redis"])
        run(compose + ["up", "-d", "worker"])
        deferred_history, _ = wait_complete(deferred_body["batch_id"])
        assert deferred_history[-1]["committed_results"] == deferred_history[-1]["execution_attempts"] == 1
        evidence["redis_outage"] = {"health": health, "durably_accepted": deferred, "recovered": deferred_history[-1]}
        run(compose + ["stop", "worker", "postgres"])
        code, health = request("GET", "/health")
        assert code == 503 and not health["postgres"] and health["redis"]
        assert request("GET", "/batches/" + batch)[0] == 503
        run(compose + ["up", "-d", "--wait", "--wait-timeout", "90", "postgres"])
        assert request("GET", "/batches/" + batch)[1]["committed_results"] == 6
        evidence["postgres_outage"] = {"health": health, "recovered": True}
        print("PASS: real dependency outages, durable deferred outbox publication and recovery", flush=True)
        logs = run(compose + ["logs", "--no-color", "--no-log-prefix", "api", "worker"], capture=True)
        assert not any(secret in logs for secret in sensitive)
        events = [value for line in logs.splitlines() if line.startswith("{") and "event" in (value := json.loads(line))]
        expected = {"batch_submitted", "task_published", "task_acquired", "execution_started", "execution_completed",
                    "result_persisted", "task_acknowledged", "worker_starting", "worker_stopped", "api_request_completed", "api_request_failed"}
        assert expected <= {value["event"] for value in events}
        assert any(value.get("batch_id") == batch and value.get("request_id") for value in events)
        assert all({"timestamp", "level", "event"} <= value.keys() for value in events)
        (directory / "operational.jsonl").write_text("".join(json.dumps(value) + "\n" for value in events), encoding="utf-8")
        evidence["observed_events"] = sorted({value["event"] for value in events})
        evidence["credentials_and_private_rules_absent"] = True
        evidence["passed"] = True
        print("PASS: structured stdout operational events, correlation identifiers and no credentials/private rules", flush=True)
        return 0
    except (OSError, subprocess.SubprocessError, ValueError, AssertionError, RuntimeError) as exc:
        print(f"API acceptance failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    finally:
        (directory / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        subprocess.run(compose + ["down", "--remove-orphans"], cwd=ROOT, env=environment, check=False)


if __name__ == "__main__":
    raise SystemExit(main())
