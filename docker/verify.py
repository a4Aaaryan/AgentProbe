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
        run(["docker", "build", "-f", "docker/Dockerfile", "--target", "test", "-t", "agentprobe:test", "."])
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
        print(f"PASS: container tests, UID, offline batch, JSONL and persistence. Volume: {project}_results")
        return 0
    except (OSError, subprocess.CalledProcessError, ValueError, RuntimeError) as exc:
        print(f"Docker verification failed: {exc}", file=sys.stderr)
        return 1
    finally:
        # No --volumes: retain results for inspection, including after failure.
        subprocess.run(compose + ["down", "--remove-orphans"], cwd=ROOT, env=environment, check=False)


if __name__ == "__main__":
    raise SystemExit(main())
