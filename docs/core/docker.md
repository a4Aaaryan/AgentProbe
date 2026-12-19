# Docker and Compose

## Verification status

Docker CLI was unavailable in this Windows execution environment: neither PATH
nor the standard Docker Desktop CLI path contained it. `python docker/verify.py`
reported `BLOCKED: Docker CLI is unavailable` and exited unsuccessfully.

The [Stage 6 GitHub Actions run 50463153717](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50463153717)
successfully executed the real acceptance script on Ubuntu at implementation
commit `64bf25101b4abca0670d9f9bcfe9a2e8d4595a77`:

- Both runtime and test images built successfully.
- All 61 offline tests passed inside the container, including POSIX SIGTERM drain.
- Execution UID was verified as 10001.
- The first offline batch completed and validated six RunRecords.
- Recreating the container preserved those records and added six more; the
  verifier confirmed twelve unique completed records and printed PASS.
- The eight Python 3.11–3.14 Linux/Windows native jobs also passed.

These are actual remote CI results, not local Docker results. The optional
Redis/PostgreSQL supporting services were not started or health-tested. Local
Docker Desktop remains unverified; run the same script on the target machine.

## Image design

`docker/Dockerfile` provides `build`, `runtime`, `test` and `final` targets.
The default final image inherits runtime. The Python slim base is pinned by
digest; runtime, test and wheel-building dependencies are pinned with wheel
hashes. Runtime receives the built package and smoke fixtures, without the test
dependencies or builder. BuildKit caches dependency downloads separately from
source changes. No apt packages or compiler toolchain are installed.

The execution image uses UID/GID 10001, an exec-form CLI entrypoint, SIGTERM
shutdown and `/results` for persistent records. Compose adds an init process,
a read-only root filesystem, writable temporary space, dropped capabilities,
no-new-privileges, CPU/memory/PID bounds and a named result volume. Batch jobs
use exit status and record validation; there is no fake HTTP health endpoint.
Redis and PostgreSQL have their own service health checks.

`.dockerignore` uses an allowlist and excludes local venvs, Git history, secrets,
environment files and result databases. No API credential is baked into an image.
Docker alone is not a hardened sandbox for executing untrusted code. In-process
Python adapters remain trusted code.

## Requirements and full acceptance command

On Windows use Docker Desktop in Linux-container mode. On Linux use Docker Engine
with Compose v2. `docker info` must succeed. Python 3.11+ is needed only for the
host-side acceptance script; the container supplies its own Python runtime.
Initial builds need access to the public image registry and PyPI; no paid cloud
deployment or API key is required.

From the repository root, on Windows or Linux:

```text
docker version
docker compose version
docker info
python docker/verify.py
```

The script builds the runtime and test images, runs the offline suite inside a
read-only non-root container, checks UID 10001, runs a six-execution batch,
validates exported RunRecords, recreates the execution container and verifies
that six earlier results persist alongside six new ones. It uses a unique
Compose project and preserves its result volume for inspection. It prints PASS
only after all those checks succeed. It passed on Ubuntu CI; it cannot run in
this local workspace because Docker is missing.

## Manual build and container tests

These commands work in PowerShell and a Linux shell:

```text
docker build -f docker/Dockerfile --target runtime -t agentprobe:runtime .
docker build -f docker/Dockerfile --target test -t agentprobe:test .
docker run --rm --read-only --tmpfs /tmp:rw,nosuid,nodev,size=128m,mode=1777 agentprobe:test
docker run --rm --entrypoint id agentprobe:runtime -u
```

The last command should print `10001`. The container suite includes a real
POSIX SIGTERM drain test that is skipped on native Windows. Native Windows tests
verify signal-handler behavior, but cannot substitute for this container test.

## Compose offline batch and persistence

```text
docker compose -f docker/compose.yaml config --quiet
docker compose -f docker/compose.yaml build engine
docker compose -f docker/compose.yaml run --rm engine
docker compose -f docker/compose.yaml run --rm engine validate-runs /results/runs.jsonl
docker compose -f docker/compose.yaml run --rm engine
docker compose -f docker/compose.yaml run --rm engine validate-runs /results/runs.jsonl
```

The initial batch should add six records. A second container using the same
volume should preserve those and add six more. Existing records are accumulated;
counts will be higher if the project already had results. `index.sqlite` and
`runs.jsonl` both live in the result volume. Export failure can be repaired from
the committed SQLite index on the next invocation.

To inspect records on the host, create a stopped container and copy the export:

```text
docker compose -f docker/compose.yaml create engine
docker compose -f docker/compose.yaml cp engine:/results/runs.jsonl ./runs-from-docker.jsonl
python -m agentprobe validate-runs runs-from-docker.jsonl
docker compose -f docker/compose.yaml down
```

The host validation command requires a native AgentProbe installation. The
copied JSONL is synthetic execution output; avoid committing real private cases
or traces. `down` preserves named volumes by default. Removing a volume deletes
its results; back up both the JSONL export and SQLite index first.

For a custom dataset, mount a host directory read-only. PowerShell:

```powershell
$caseDirectory = (Resolve-Path examples/retail_agent).Path
docker compose -f docker/compose.yaml run --rm --volume "${caseDirectory}:/inputs:ro" engine run --dataset /inputs/smoke.json --agent reference --output-dir /results
```

Linux:

```bash
docker compose -f docker/compose.yaml run --rm --volume "$PWD/examples/retail_agent:/inputs:ro" engine run --dataset /inputs/smoke.json --agent reference --output-dir /results
```

Named volumes avoid common host UID/ACL mismatches. If using a host result bind
mount instead, it must be writable by UID 10001. Do not run simultaneous native
or container writers against the same standalone SQLite/JSONL output directory.
Scaling the engine service does not implement distributed execution.

## Configuration and graceful shutdown

Compose accepts these environment variables (or a local uncommitted `.env`
selected using Compose's `--env-file` option):

| Variable | Default |
| --- | --- |
| AGENTPROBE_DATASET | `/app/examples/retail_agent/smoke.json` |
| AGENTPROBE_REPEATS | `2` |
| AGENTPROBE_CONCURRENCY | `2` |
| AGENTPROBE_SEED | `41` |
| AGENTPROBE_TIMEOUT | `60` seconds per run |
| AGENTPROBE_CPUS | `1.0` |
| AGENTPROBE_MEMORY | `512m` |
| AGENTPROBE_STOP_GRACE | `75s` |
| AGENTPROBE_POSTGRES_PASSWORD_FILE | `./secrets/postgres_password`, relative to docker/ |

For example, PowerShell:

```powershell
$env:AGENTPROBE_CONCURRENCY = "4"
$env:AGENTPROBE_MEMORY = "768m"
docker compose -f docker/compose.yaml run --rm engine
```

Linux:

```bash
AGENTPROBE_CONCURRENCY=4 AGENTPROBE_MEMORY=768m docker compose -f docker/compose.yaml run --rm engine
```

For a foreground service container use `docker compose -f docker/compose.yaml up
--abort-on-container-exit --exit-code-from engine engine`; stop it from another
terminal with `docker compose -f docker/compose.yaml stop engine`. SIGTERM stops
new runs, drains active runs and persists each completed record. Set the stop
grace period longer than the per-run timeout plus export overhead. Hard kills,
blocking adapters and indefinitely suppressed cancellation cannot be made
graceful by Docker. Native execution remains available independently.

## Optional supporting services

Redis and PostgreSQL are declared behind the `supporting` profile. The Stage 6
engine does not connect to them. No workers, shared result store, distributed
budgeting or dashboard service are implied by these declarations.

Create a local secret without printing its contents, then start the services:

```text
python docker/create_local_secret.py
docker compose -f docker/compose.yaml --profile supporting up -d redis postgres
docker compose -f docker/compose.yaml --profile supporting ps
docker compose -f docker/compose.yaml --profile supporting logs redis postgres
docker compose -f docker/compose.yaml --profile supporting down
```

The password file is ignored by Git and excluded from the image context. Keep it
private; adjust Windows ACLs to suit the machine. No fixed password is committed.
Changing the file does not rotate credentials in an already initialized database.
Supporting services publish no host ports and have persistent named volumes.
These are local demonstrations, not production database/Redis deployments.

Stage 6.1 adds a second ignored password file for Redis and a secret-derived ACL.
The verifier creates private per-project password files under ignored runs/,
starts both services with health checks, verifies rejected unauthenticated and
successful authenticated access, writes values, recreates both containers and
checks persistence. Builds record the tested source revision. Subsequent CI
results establish these checks actually ran; YAML parsing alone does not.

The Stage 6.1 service checks passed in
[CI run 50474396981](https://github.com/a4Aaaryan/AgentProbe/actions/runs/50474396981).
Both services became healthy, rejected unauthenticated access, accepted
authenticated writes and retained the values after container recreation. Redis
ACL permissions are explicit after privilege drop. New PostgreSQL databases use
SCRAM host authentication, including loopback TCP; readiness performs an
authenticated TCP query. Existing initialized volumes do not adopt new initdb
authentication settings automatically; migrate their pg_hba.conf deliberately.
File-backed secrets retain host modes: generated files are read-only for service
UIDs and kept under a private POSIX directory; apply Windows ACLs separately.

## Rebuilding locks and updating images

Inputs under `docker/requirements-*.in` pin the full dependency closure. After a
deliberate dependency update, regenerate wheel hashes with:

```text
python docker/lock_dependencies.py
python docker/verify.py
```

The lock updater reads public PyPI release metadata and requires network access.
Docker installs binary wheels with hash checking and runs `pip check`. Verify
package compatibility on the target platform after changing pins. Image digests
are explicit in Dockerfile/Compose; update them deliberately and rerun acceptance
checks. Digest pinning fixes inputs but does not imply bit-for-bit image output
across arbitrary build platforms or tool versions.

References: [Docker multi-stage builds](https://docs.docker.com/build/building/multi-stage/)
and [Compose service configuration](https://docs.docker.com/reference/compose-file/services/).
