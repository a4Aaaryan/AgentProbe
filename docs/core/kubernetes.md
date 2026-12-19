# Minimal local Kubernetes demonstration

Stage 8 reuses the existing distributed image, CLI, Redis Streams and PostgreSQL
recovery implementation. No additional scheduler, API server, pooling, monitoring
stack, autoscaler or paid provider is introduced. Real kind acceptance for this
revision is pending CI; manifest parsing alone does not demonstrate Kubernetes
execution. Local Docker/kind/kubectl are unavailable on the development machine.

## Prerequisites and automatic demonstration

Install Python 3.11+, Docker with Linux containers, kind **v0.33.0** and kubectl
**v1.37.0**. The committed one-node cluster configuration pins the official
Kubernetes v1.37.0 node image by digest. Initial image pulls require network access.
A four-vCPU/16-GB host is sufficient for the intended small demonstration;
actual CI resources and results will be recorded after verification.

From the repository root, on Windows PowerShell or Linux:

```text
python deploy/verify_kind.py
```

This builds the existing `distributed` Docker target, creates a fresh uniquely
named kind cluster with its own kubeconfig, generates private local password
files and a Kubernetes Secret, deploys all manifests and executes the acceptance
sequence below. It saves evidence and validated JSONL under the printed
`runs/agentprobe-kind-.../` directory, then deletes only the cluster it created.
It refuses an already existing cluster name. No host kubeconfig context is used.

To retain a newly created cluster for exploration:

```text
python deploy/verify_kind.py --cluster-name agentprobe-demo --keep-cluster
```

The script prints the dedicated kubeconfig path. Use that path with
`kubectl --kubeconfig PATH --context kind-agentprobe-demo -n agentprobe ...`.
Do not upload the kubeconfig or secret files. CI artifacts include only evidence
JSON and synthetic RunRecord JSONL.

## Exact manual startup and CLI commands

The following is PowerShell. Use a fresh cluster name; skip this section if the
automatic script already created `agentprobe-demo`.

```powershell
New-Item -ItemType Directory -Force runs/kind-demo | Out-Null
$taskRevision = git rev-parse HEAD
docker build -f docker/Dockerfile --target distributed --build-arg "SOURCE_REVISION=$taskRevision" -t agentprobe:distributed .
kind create cluster --name agentprobe-demo --config deploy/kind.yaml --kubeconfig runs/kind-demo/kubeconfig --wait 120s
kind load docker-image agentprobe:distributed --name agentprobe-demo

function ap-kubectl { & kubectl --kubeconfig runs/kind-demo/kubeconfig --context kind-agentprobe-demo -n agentprobe @args }
ap-kubectl apply -f deploy/kubernetes/00-namespace.yaml
python docker/create_local_secret.py
ap-kubectl create secret generic agentprobe-credentials --from-file=redis_password=docker/secrets/redis_password --from-file=postgres_password=docker/secrets/postgres_password
ap-kubectl apply -f deploy/kubernetes
ap-kubectl rollout status deployment/redis --timeout=180s
ap-kubectl rollout status deployment/postgres --timeout=180s
ap-kubectl rollout status deployment/worker --timeout=180s
ap-kubectl wait --for=condition=Ready pod/agentprobe-cli --timeout=120s
ap-kubectl exec agentprobe-cli -- agentprobe distributed init
ap-kubectl exec agentprobe-cli -- agentprobe distributed submit --dataset /app/examples/retail_agent/smoke.json --batch-id manual-kind-001 --repeats 2 --seed 41
ap-kubectl exec agentprobe-cli -- agentprobe distributed status --batch-id manual-kind-001
```

Wait for status `finished: true` and six committed results. The native engine
and all commands remain usable without Kubernetes. Reuse an explicit batch ID
only for an identical submission; give a new intentional batch a new ID.

```powershell
ap-kubectl scale deployment/worker --replicas=3
ap-kubectl rollout status deployment/worker --timeout=120s
ap-kubectl exec agentprobe-cli -- agentprobe distributed submit --dataset /app/examples/retail_agent/smoke.json --batch-id manual-kind-002 --repeats 8 --seed 41
ap-kubectl exec agentprobe-cli -- agentprobe distributed status --batch-id manual-kind-002
ap-kubectl exec agentprobe-cli -- agentprobe distributed export --batch-id manual-kind-002 --output /tmp/results.jsonl
ap-kubectl exec agentprobe-cli -- agentprobe validate-runs /tmp/results.jsonl
ap-kubectl cp agentprobe-cli:/tmp/results.jsonl runs/kind-demo/results.jsonl
```

Export after batch completion for a complete snapshot. The utility pod's `/tmp`
is ephemeral; PostgreSQL retains durable results, so export again if this pod is
recreated. It has no network listener or Service and only runs existing CLI
commands through `kubectl exec`.

## Actual acceptance sequence

The automatic script makes these assertions against the real cluster:

1. Deploy healthy Redis/PostgreSQL, one worker and the CLI utility pod, initialize
   the existing schema and submit six offline executions. Require six unique
   completed results and attempts.
2. Kill the idle worker container with SIGKILL from the kind node's ancestor PID
   namespace. Require actual CRI exit code **137**, a higher restart count, the
   same pod UID and a Ready replacement container. This checks restart behavior.
3. Scale the worker Deployment from one to three. Submit twelve tasks using a
   core retail fixture with a labelled twelve-second asynchronous tool delay.
   This creates an observable active-work window, not a scaling benchmark.
4. Confirm three active PostgreSQL lease owners and map one owner to its pod
   using `--worker-id $(POD_NAME)`. SIGKILL that worker container, verify exit 137,
   then forcibly delete its pod with `--grace-period=0 --force`. Require the old
   attempt to become `abandoned`, a distinct attempt to commit its logical task,
   twelve unique results in thirteen attempts, one recovered infrastructure
   failure and committed participation by multiple workers.
5. Export and validate those twelve RunRecords. Scale PostgreSQL to zero, wait
   for its old pod to terminate, then restore one replica. Require a different
   PostgreSQL pod UID, the same PVC UID and a byte-identical validated export.
   Stopping the database before replacement avoids overlapping database writers
   on the local ReadWriteOnce volume.
6. Reduce workers to one, submit another delayed task and confirm its active
   lease. Delete its pod normally with the configured 75-second grace. Require
   the original attempt to commit, one result/attempt and no recovery. This
   demonstrates graceful drain, separately from forced failure.

Force-deleting a Kubernetes API object alone does not prove its process stopped.
The script records actual container termination before forced pod deletion.
No node partition, cluster crash, disk failure or multi-node failover is tested.
Worker recovery remains at least once; PostgreSQL uniquely commits logical
results, but repeated execution is possible. No exactly-once execution claim.

## Configuration and boundaries

| Component | Replicas | CPU request / limit | Memory request / limit | Storage |
| --- | ---: | --- | --- | --- |
| Worker | 1 by default; `kubectl scale` | 100m / 1 | 128 / 512 MiB | Private per-attempt SQLite; `/tmp` emptyDir |
| Redis | 1 | 100m / 500m | 128 / 256 MiB | 1 GiB PVC, AOF, no eviction |
| PostgreSQL | 1 | 100m / 500m | 256 / 512 MiB | 2 GiB PVC |
| CLI utility pod | 1 | 100m / 500m | 128 / 256 MiB | Ephemeral export files |

Edit resource fields in `deploy/kubernetes/` and apply the manifests to configure
allocations. Worker replica counts are ordinary Deployment settings. Recovery
settings live in `agentprobe-config`; restart workers after changing their
environment. Worker concurrency defaults to one through its existing CLI flag.
The worker identity flag is optional; outside Kubernetes its generated UUID
default is unchanged. Attempt UUIDs and ownership generations still fence commits
even if a restarted container reuses a pod name.

Workers run as UID/GID 10001 with a read-only root filesystem, dropped capabilities
and Secret-file references. Init containers wait for authenticated service access.
Worker startup/readiness probes check authenticated Redis and PostgreSQL; there
is deliberately no dependency-driven worker liveness restart loop. Failed worker
processes are restarted by Kubernetes (`Always`); the existing bounded dependency
retries and lease recovery remain authoritative. Redis/PostgreSQL use authenticated
startup/readiness/liveness probes. Their official entrypoints initialize volume
ownership and drop privileges as in the tested Compose images. Service ports are
cluster-internal; no Ingress, load balancer or paid cloud is needed.

The default worker grace is 75 seconds for a 60-second execution timeout plus
persistence overhead. Keep them aligned if changing execution budgets. Redis and
PostgreSQL Deployments each have one replica and use `Recreate` for updates.
Do not scale these database Deployments above one. Their node-local PVCs survive
pod recreation but do **not** survive deleting the kind cluster. There are no
backups, replicated databases or production availability guarantees in this demo.
Docker/Kubernetes alone is not a hardened sandbox for untrusted Python agents.

## Cleanup

The automatic demonstration deletes its cluster unless `--keep-cluster` is used.
After exporting any results you want to keep:

```text
kind delete cluster --name agentprobe-demo
```

This removes the whole named demonstration cluster and its node-local volumes.
Ignored local evidence remains under `runs/`. To retain the cluster but remove
the application and its PVCs instead, use its dedicated kubeconfig/context:

```text
kubectl --kubeconfig runs/kind-demo/kubeconfig --context kind-agentprobe-demo delete namespace agentprobe
```

References: [kind quick start](https://kind.sigs.k8s.io/docs/user/quick-start/),
[pinned node release](https://github.com/kubernetes-sigs/kind/releases/tag/v0.33.0),
[Kubernetes termination](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/#pod-termination)
and [probe semantics](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/).
