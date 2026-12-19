"""Real local Docker acceptance checks; exits nonzero when Docker is unavailable.

Run from any directory with Python 3.11+. Requires Docker and Compose v2.
Builds local images and preserves the uniquely named results volume for inspection.
"""

import json
import os
import shutil
import subprocess
import sys
import uuid
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if not shutil.which("docker"):
        print("BLOCKED: Docker CLI is unavailable. See docs/core/docker.md.", file=sys.stderr)
        return 2
    project = "agentprobe-verify-" + uuid.uuid4().hex[:10]
    compose = ["docker", "compose", "-p", project, "-f", str(ROOT / "docker/compose.yaml")]
    environment = {**os.environ, "AGENTPROBE_REPEATS": "2", "AGENTPROBE_CONCURRENCY": "2",
                   "AGENTPROBE_SEED": "41", "AGENTPROBE_TIMEOUT": "30",
                   "AGENTPROBE_DATASET": "/app/examples/retail_agent/smoke.json"}
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    environment["AGENTPROBE_SOURCE_REVISION"] = revision
    for name in ("postgres", "redis"):
        path = ROOT / "runs" / project / "secrets" / f"{name}_password"
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as output:
            output.write(secrets.token_urlsafe(32) + "\n")
        path.chmod(0o444)
        environment[f"AGENTPROBE_{name.upper()}_PASSWORD_FILE"] = str(path)

    def run(arguments, capture=False):
        print("+ " + " ".join(arguments), flush=True)
        return subprocess.run(arguments, cwd=ROOT, env=environment, check=True,
                              text=True, stdout=subprocess.PIPE if capture else None).stdout

    def count():
        code = ("import json; from pathlib import Path; from agentprobe.contracts import RunRecord; "
                "p=Path('/results/runs.jsonl'); "
                "runs=[RunRecord.model_validate_json(line) for line in p.read_text().splitlines() if line.strip()]; "
                "assert all(r.execution_status == 'completed' for r in runs); "
                "assert len({r.run_id for r in runs}) == len(runs); print(json.dumps(len(runs)))")
        return json.loads(run(compose + ["run", "--rm", "--no-deps", "--entrypoint", "python", "engine", "-c", code], capture=True))

    try:
        run(["docker", "info"], capture=True)
        run(compose + ["config", "--quiet"])
        run(compose + ["build", "engine"])
        run(["docker", "build", "-f", "docker/Dockerfile", "--target", "test", "--build-arg",
             f"SOURCE_REVISION={revision}", "-t", "agentprobe:test", "."])
        run(["docker", "run", "--rm", "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=128m,mode=1777", "agentprobe:test"])
        uid = run(compose + ["run", "--rm", "--no-deps", "--entrypoint", "id", "engine", "-u"], capture=True).strip()
        if uid != "10001":
            raise RuntimeError("Execution container must run as UID 10001")
        run(compose + ["run", "--rm", "--no-deps", "engine"])
        if count() != 6:
            raise RuntimeError("First smoke batch must persist six valid records")
        run(compose + ["run", "--rm", "--no-deps", "engine", "validate-runs", "/results/runs.jsonl"])
        # Recreate the container with the same named volume; previous results survive.
        run(compose + ["run", "--rm", "--no-deps", "engine"])
        if count() != 12:
            raise RuntimeError("Recreated container must retain six previous records and add six")
        run(compose + ["--profile", "supporting", "up", "-d", "--wait", "--wait-timeout", "120", "redis", "postgres"])
        unauthenticated = run(compose + ["exec", "-T", "redis", "redis-cli", "ping"], capture=True)
        if "NOAUTH" not in unauthenticated:
            raise RuntimeError("Redis must reject unauthenticated commands")
        redis_auth = 'export REDISCLI_AUTH="$(cat /run/secrets/redis_password)"; '
        run(compose + ["exec", "-T", "redis", "sh", "-ec", redis_auth + f"redis-cli --no-auth-warning SET agentprobe:persistence {project}"])
        pg_auth = 'export PGPASSWORD="$(cat /run/secrets/postgres_password)"; '
        pg_command = "psql -h 127.0.0.1 -U agentprobe -d agentprobe -v ON_ERROR_STOP=1 -At -c "
        unauthenticated = subprocess.run(compose + ["exec", "-T", "postgres", "psql", "-h", "127.0.0.1",
                                        "-U", "agentprobe", "-d", "agentprobe", "-w", "-c", "SELECT 1"],
                                        cwd=ROOT, env=environment, capture_output=True, text=True)
        if unauthenticated.returncode == 0:
            raise RuntimeError("PostgreSQL TCP must require authentication")
        run(compose + ["exec", "-T", "postgres", "sh", "-ec", pg_auth + pg_command
                       + f'"CREATE TABLE persistence_check (value TEXT PRIMARY KEY); INSERT INTO persistence_check VALUES (\'{project}\');"'])
        run(compose + ["--profile", "supporting", "stop", "redis", "postgres"])
        run(compose + ["--profile", "supporting", "rm", "-f", "redis", "postgres"])
        run(compose + ["--profile", "supporting", "up", "-d", "--wait", "--wait-timeout", "120", "redis", "postgres"])
        redis_value = run(compose + ["exec", "-T", "redis", "sh", "-ec", redis_auth + "redis-cli --no-auth-warning GET agentprobe:persistence"], capture=True).strip()
        pg_value = run(compose + ["exec", "-T", "postgres", "sh", "-ec", pg_auth + pg_command
                                + '"SELECT value FROM persistence_check;"'], capture=True).strip()
        if redis_value != project or pg_value != project:
            raise RuntimeError("Authenticated supporting-service data did not survive recreation")
        print("PASS: Redis/PostgreSQL health, rejected unauthenticated access, authenticated access and persistence")
        print(f"PASS: container tests, UID, offline batch, JSONL and persistence. Volume: {project}_results")
        return 0
    except (OSError, subprocess.CalledProcessError, ValueError, RuntimeError) as exc:
        print(f"Docker verification failed: {exc}", file=sys.stderr)
        logs = subprocess.run(compose + ["--profile", "supporting", "logs", "--no-color", "--tail", "60", "redis", "postgres"],
                              cwd=ROOT, env=environment, capture_output=True, text=True, check=False)
        diagnostics = logs.stdout + logs.stderr
        for name in ("POSTGRES", "REDIS"):
            diagnostics = diagnostics.replace(Path(environment[f"AGENTPROBE_{name}_PASSWORD_FILE"]).read_text().strip(), "[REDACTED]")
        print(diagnostics, file=sys.stderr)
        return 1
    finally:
        # No --volumes: retain results for inspection, including after failure.
        subprocess.run(compose + ["--profile", "supporting", "down", "--remove-orphans"], cwd=ROOT, env=environment, check=False)


if __name__ == "__main__":
    raise SystemExit(main())
