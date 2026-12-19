"""Run the Stage 7C local Docker experiment; no paid services or live models."""

import json
import os
import secrets
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if not shutil.which("docker"):
        print("BLOCKED: Docker CLI unavailable; measured experiments require real services.", file=sys.stderr)
        return 2
    project = "agentprobe-bench-" + uuid.uuid4().hex[:10]
    directory = ROOT / "runs" / project
    output = directory / "results"
    output.mkdir(parents=True)
    output.chmod(0o777)  # Synthetic evidence only, writable by the container UID.
    environment = dict(os.environ)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    environment["AGENTPROBE_SOURCE_REVISION"] = revision
    compose = ["docker", "compose", "-p", project, "-f", str(ROOT / "docker/compose.yaml"), "--profile", "distributed"]
    for name in ("postgres", "redis"):
        path = directory / "secrets" / f"{name}_password"
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o444), "w") as secret:
            secret.write(secrets.token_urlsafe(32) + "\n")
        path.chmod(0o444)
        environment[f"AGENTPROBE_{name.upper()}_PASSWORD_FILE"] = str(path)

    def run(arguments, capture=False):
        print("+ " + " ".join(arguments), flush=True)
        return subprocess.run(arguments, cwd=ROOT, env=environment, text=True, check=True,
                              stdout=subprocess.PIPE if capture else None).stdout

    container = project + "-controller"
    try:
        run(["docker", "build", "-f", "docker/Dockerfile", "--target", "benchmark",
             "--build-arg", f"SOURCE_REVISION={revision}", "-t", "agentprobe:benchmark", "."])
        run(compose + ["up", "-d", "--wait", "--wait-timeout", "120", "redis", "postgres"])
        command = ["docker", "run", "--name", container, "--init", "--read-only", "--cpus", "4", "--memory", "2g",
                   "--pids-limit", "256", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                   "--tmpfs", "/tmp:rw,nosuid,nodev,size=256m,mode=1777", "--network", project + "_default",
                   "--mount", f"type=bind,src={output},dst=/results",
                   "-e", "AGENTPROBE_REDIS_HOST=redis", "-e", "AGENTPROBE_POSTGRES_HOST=postgres",
                   "-e", "AGENTPROBE_REDIS_PASSWORD_FILE=/run/secrets/redis_password",
                   "-e", "AGENTPROBE_POSTGRES_PASSWORD_FILE=/run/secrets/postgres_password"]
        for name in ("redis", "postgres"):
            command += ["--mount", f"type=bind,src={environment[f'AGENTPROBE_{name.upper()}_PASSWORD_FILE']},dst=/run/secrets/{name}_password,readonly"]
        run(command + ["agentprobe:benchmark"])
        allocations = {}
        for service, name in (("workers", container), ("redis", run(compose + ["ps", "-q", "redis"], True).strip()),
                              ("postgres", run(compose + ["ps", "-q", "postgres"], True).strip())):
            actual = json.loads(run(["docker", "inspect", "--format", "{{json .HostConfig}}", name], True))
            allocations[service] = {key: actual[key] for key in ("NanoCpus", "Memory", "PidsLimit", "CpuQuota", "CpuPeriod", "CpusetCpus")}
        (output / "docker-allocations.json").write_text(json.dumps(allocations, indent=2) + "\n")
        print(f"PASS: repeated 1/2/4-worker experiments. Measured evidence: {output}")
        return 0
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"Benchmark failed: {type(exc).__name__}; partial observations remain in {output}", file=sys.stderr)
        return 1
    finally:
        subprocess.run(["docker", "rm", "-f", container], cwd=ROOT, env=environment, check=False)
        subprocess.run(compose + ["down", "--remove-orphans"], cwd=ROOT, env=environment, check=False)


if __name__ == "__main__":
    raise SystemExit(main())
