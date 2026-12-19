"""Real Stage 7A acceptance: PostgreSQL + Redis + independent worker containers.

No benchmarks or fault/recovery claims. Docker must be installed; no paid APIs.
"""

import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if not shutil.which("docker"):
        print("BLOCKED: Docker CLI unavailable; distributed acceptance requires real services.", file=sys.stderr)
        return 2
    project = "agentprobe-dist-" + uuid.uuid4().hex[:10]
    directory = ROOT / "runs" / project
    compose = ["docker", "compose", "-p", project, "-f", str(ROOT / "docker/compose.yaml"), "--profile", "distributed"]
    environment = {**os.environ, "AGENTPROBE_QUEUE_NAMESPACE": "acceptance"}
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    environment["AGENTPROBE_SOURCE_REVISION"] = revision
    for name in ("postgres", "redis"):
        path = directory / "secrets" / f"{name}_password"
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o444), "w") as output:
            output.write(secrets.token_urlsafe(32) + "\n")
        environment[f"AGENTPROBE_{name.upper()}_PASSWORD_FILE"] = str(path)

    def run(arguments, capture=False):
        print("+ " + " ".join(arguments), flush=True)
        return subprocess.run(arguments, cwd=ROOT, env=environment, check=True, text=True,
                              stdout=subprocess.PIPE if capture else None).stdout

    def cli(*arguments, capture=False):
        return run(compose + ["run", "--rm", "--no-deps", "worker", "distributed", *arguments], capture)

    try:
        run(compose + ["build", "worker"])
        run(["docker", "build", "-f", "docker/Dockerfile", "--target", "distributed-test",
             "--build-arg", f"SOURCE_REVISION={revision}", "-t", "agentprobe:distributed-test", "."])
        run(compose + ["up", "-d", "--wait", "--wait-timeout", "120", "redis", "postgres"])
        cli("init")
        test_command = ["docker", "run", "--rm", "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=128m,mode=1777",
                        "--network", project + "_default", "-e", "AGENTPROBE_INTEGRATION=1",
                        "-e", "AGENTPROBE_REDIS_HOST=redis", "-e", "AGENTPROBE_POSTGRES_HOST=postgres",
                        "-e", "AGENTPROBE_REDIS_PASSWORD_FILE=/run/secrets/redis_password",
                        "-e", "AGENTPROBE_POSTGRES_PASSWORD_FILE=/run/secrets/postgres_password",
                        "-e", "AGENTPROBE_QUEUE_NAMESPACE=integration"]
        for name in ("redis", "postgres"):
            test_command += ["--mount", f"type=bind,src={environment[f'AGENTPROBE_{name.upper()}_PASSWORD_FILE']},dst=/run/secrets/{name}_password,readonly"]
        run(test_command + ["agentprobe:distributed-test"])
        batch = project + "-batch"
        cli("submit", "--dataset", "/app/examples/retail_agent/smoke.json", "--batch-id", batch, "--repeats", "4", "--seed", "41")
        # Identical retry of a submission must not create another batch's work.
        cli("submit", "--dataset", "/app/examples/retail_agent/smoke.json", "--batch-id", batch, "--repeats", "4", "--seed", "41")
        run(compose + ["up", "-d", "--scale", "worker=2", "worker"])
        deadline = time.monotonic() + 90
        while True:
            status = json.loads(cli("status", "--batch-id", batch, capture=True))
            if status["committed_results"] == 12:
                break
            if time.monotonic() > deadline:
                raise RuntimeError("Independent workers did not complete the batch")
            time.sleep(1)
        if status["execution_attempts"] != 12 or status["states"] != {"completed": 12}:
            raise RuntimeError("Unexpected logical task or attempt count")
        cli("export", "--batch-id", batch, "--output", "/results/actual-runs.jsonl")
        run(compose + ["run", "--rm", "--no-deps", "worker", "validate-runs", "/results/actual-runs.jsonl"])
        container = "export-" + uuid.uuid4().hex[:10]
        run(compose + ["run", "--name", container, "--no-deps", "worker", "validate-runs", "/results/actual-runs.jsonl"])
        run(["docker", "cp", f"{container}:/results/actual-runs.jsonl", str(directory / "actual-runs.jsonl")])
        run(["docker", "rm", container])
        (directory / "status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
        print("PASS: two independent worker containers, 12 unique logical results/attempts, idempotent submission and on-demand JSONL")
        return 0
    except (OSError, subprocess.CalledProcessError, ValueError, RuntimeError) as exc:
        print(f"Distributed verification failed: {type(exc).__name__}", file=sys.stderr)
        logs = subprocess.run(compose + ["logs", "--no-color", "--tail", "50", "worker"],
                              cwd=ROOT, env=environment, capture_output=True, text=True)
        print(logs.stdout, file=sys.stderr)
        return 1
    finally:
        subprocess.run(compose + ["down", "--remove-orphans"], cwd=ROOT, env=environment, check=False)


if __name__ == "__main__":
    raise SystemExit(main())
