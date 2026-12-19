"""Create a private local kind cluster and demonstrate the existing worker system.

No dependency other than Python, Docker, kind and kubectl on the host.
Cluster deletion is limited to the fresh cluster created by this invocation.
"""

import argparse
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


class Demonstration:
    def __init__(self, name):
        self.name = name
        self.directory = ROOT / "runs" / ("agentprobe-kind-" + uuid.uuid4().hex[:10])
        self.directory.mkdir(parents=True, mode=0o700)
        self.context = "kind-" + name
        self.kubeconfig = self.directory / "kubeconfig"
        self.kubectl = ["kubectl", "--kubeconfig", str(self.kubeconfig), "--context", self.context, "-n", "agentprobe"]
        self.created = False
        self.evidence = {"cluster_name": name, "context": self.context}

    def run(self, arguments, *, input_text=None, quiet=False, timeout=180):
        if not quiet:
            print("+ " + " ".join(arguments), flush=True)
        result = subprocess.run(arguments, cwd=ROOT, input=input_text, capture_output=True, text=True,
                                timeout=timeout, check=True)
        return result.stdout

    def k(self, *arguments, **kwargs):
        return self.run(self.kubectl + list(arguments), **kwargs)

    def objects(self, resource, selector):
        return json.loads(self.k("get", resource, "-l", "app=" + selector, "-o", "json", quiet=True))["items"]

    def cli(self, *arguments):
        return self.k("exec", "agentprobe-cli", "--", "agentprobe", *arguments)

    def inspect(self, batch):
        return json.loads(self.k("exec", "-i", "agentprobe-cli", "--", "python", "-", batch,
            input_text=(ROOT / "deploy/inspect_store.py").read_text(encoding="utf-8"), quiet=True))

    def wait(self, description, operation, timeout=150):
        deadline = time.monotonic() + timeout
        while True:
            value = operation()
            if value:
                return value
            if time.monotonic() >= deadline:
                raise RuntimeError("Timed out: " + description)
            time.sleep(.5)

    def wait_batch(self, batch, count):
        evidence = self.wait("batch completion", lambda: (value if (value := self.inspect(batch))["status"]["finished"] else None))
        status, results = evidence["status"], evidence["results"]
        if (status["committed_results"] != count or status["states"] != {"completed": count}
                or len({r["task_id"] for r in results}) != count or len({r["run_id"] for r in results}) != count
                or any(r["execution_status"] != "completed" for r in results)):
            raise RuntimeError("Unexpected logical results or execution failures")
        return evidence

    def active(self, batch, count=1):
        def check():
            evidence = self.inspect(batch)
            active = [t for t in evidence["tasks"] if t["state"] == "running" and t["lease_active"]]
            return active if len({t["owner"] for t in active}) >= count else None
        return self.wait("confirmed active PostgreSQL leases", check, timeout=35)

    def hard_kill(self, pod):
        status = next(s for s in pod["status"]["containerStatuses"] if s["name"] == "worker")
        container = status["containerID"].split("://", 1)[1]
        node = pod["spec"]["nodeName"]
        original = json.loads(self.run(["docker", "exec", node, "crictl", "inspect", container], quiet=True))
        pid = int(original["info"]["pid"])
        if node != self.name + "-control-plane" or pid <= 1:
            raise RuntimeError("Refusing to signal outside this demonstration's kind node")
        # Signal from the ancestor PID namespace: reliably kills the container's PID 1.
        self.run(["docker", "exec", node, "sh", "-c", 'kill -KILL "$1"', "sh", str(pid)])

        def exited():
            current = json.loads(self.run(["docker", "exec", node, "crictl", "inspect", container], quiet=True))
            return current["status"] if current["status"]["state"] == "CONTAINER_EXITED" else None
        ended = self.wait("actual SIGKILL exit", exited, timeout=20)
        if ended["exitCode"] != 137:
            raise RuntimeError("Worker did not terminate through SIGKILL")
        return {"pod": pod["metadata"]["name"], "pod_uid": pod["metadata"]["uid"],
                "container_id": container, "node_pid": pid, "exit_code": ended["exitCode"],
                "restart_count_before": status["restartCount"]}

    def start(self):
        names = self.run(["kind", "get", "clusters"], quiet=True).split()
        if self.name in names:
            raise RuntimeError("Cluster already exists; choose a fresh --cluster-name")
        revision = self.run(["git", "rev-parse", "HEAD"], quiet=True).strip()
        self.evidence["source_revision"] = revision
        self.run(["docker", "build", "-f", "docker/Dockerfile", "--target", "distributed", "--build-arg",
                  "SOURCE_REVISION=" + revision, "-t", "agentprobe:distributed", "."], timeout=600)
        self.created = True  # This fresh name is ours, including partial creation failures.
        self.run(["kind", "create", "cluster", "--name", self.name, "--config", "deploy/kind.yaml",
                  "--kubeconfig", str(self.kubeconfig), "--wait", "120s"], timeout=300)
        self.run(["kind", "load", "docker-image", "agentprobe:distributed", "--name", self.name], timeout=300)
        self.k("apply", "-f", "deploy/kubernetes/00-namespace.yaml")
        secret_dir = self.directory / "secrets"
        secret_dir.mkdir(mode=0o700)
        for key in ("redis_password", "postgres_password"):
            with os.fdopen(os.open(secret_dir / key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as output:
                output.write(secrets.token_urlsafe(32))
        self.k("create", "secret", "generic", "agentprobe-credentials",
               "--from-file=redis_password=" + str(secret_dir / "redis_password"),
               "--from-file=postgres_password=" + str(secret_dir / "postgres_password"))
        self.k("apply", "-f", "deploy/kubernetes")
        for deployment in ("redis", "postgres", "worker"):
            print(self.k("rollout", "status", "deployment/" + deployment, "--timeout=180s"), end="")
        self.k("wait", "--for=condition=Ready", "pod/agentprobe-cli", "--timeout=120s")
        self.cli("distributed", "init")
        self.evidence["versions"] = {
            "kind": self.run(["kind", "version"], quiet=True).strip(),
            "kubernetes": json.loads(self.k("version", "-o", "json", quiet=True)),
            "node": json.loads(self.k("get", "nodes", "-o", "json", quiet=True))["items"][0]["status"]["nodeInfo"]}

    def demonstrate(self):
        first = "kind-single-" + uuid.uuid4().hex[:8]
        self.cli("distributed", "submit", "--dataset", "/app/examples/retail_agent/smoke.json", "--batch-id", first,
                 "--repeats", "2", "--seed", "41")
        self.evidence["single_worker"] = self.wait_batch(first, 6)
        if self.evidence["single_worker"]["status"]["execution_attempts"] != 6:
            raise RuntimeError("Normal batch unexpectedly retried")
        print("PASS: one worker completed six offline cases", flush=True)

        pod = self.objects("pods", "agentprobe-worker")[0]
        restart = self.hard_kill(pod)
        def restarted():
            pods = self.objects("pods", "agentprobe-worker")
            for item in pods:
                for status in item["status"].get("containerStatuses", []):
                    if (item["metadata"]["uid"] == restart["pod_uid"] and status["name"] == "worker"
                            and status["restartCount"] > restart["restart_count_before"] and status["ready"]):
                        return {"pod_uid": item["metadata"]["uid"], "restart_count": status["restartCount"]}
        restart["restarted"] = self.wait("container restart in the same pod", restarted)
        self.evidence["container_restart"] = restart
        print("PASS: SIGKILL exit 137 followed by container restart in the same pod", flush=True)

        self.k("scale", "deployment/worker", "--replicas=3")
        self.k("rollout", "status", "deployment/worker", "--timeout=120s")
        ready = self.objects("pods", "agentprobe-worker")
        if len(ready) != 3:
            raise RuntimeError("Expected three worker replicas")
        self.evidence["scaled_pods"] = [{"name": p["metadata"]["name"], "uid": p["metadata"]["uid"]} for p in ready]
        fixture = """from pathlib import Path
from agentprobe.io import load_cases
from agentprobe.contracts import FaultSpec
case=load_cases('/app/examples/retail_agent/smoke.json')[2].model_copy(deep=True)
case.case_id='kind-recovery'
case.dataset_version='core-kind-demo-v1'
case.fault_schedule=[FaultSpec(fault_id='active-work-window',kind='delay',invocation_number=1,delay_ms=12000)]
Path('/tmp/kind-demo.json').write_text(case.model_dump_json())
"""
        self.k("exec", "-i", "agentprobe-cli", "--", "python", "-", input_text=fixture)
        batch = "kind-forced-" + uuid.uuid4().hex[:8]
        self.cli("distributed", "submit", "--dataset", "/tmp/kind-demo.json", "--batch-id", batch,
                 "--repeats", "12", "--seed", "41")
        active = self.active(batch, count=3)
        target = active[0]
        victim = next(p for p in self.objects("pods", "agentprobe-worker") if target["owner"] == p["metadata"]["name"] + "-0")
        forced = {"confirmed_active_task": target, "simultaneously_active": active, **self.hard_kill(victim)}
        self.k("delete", "pod", victim["metadata"]["name"], "--grace-period=0", "--force", "--wait=false")
        self.k("rollout", "status", "deployment/worker", "--timeout=120s")
        recovered = self.wait_batch(batch, 12)
        attempt = next(a for a in recovered["attempts"] if a["attempt_id"] == target["active_attempt_id"])
        result = next(r for r in recovered["results"] if r["task_id"] == target["task_id"])
        if (attempt["state"] != "abandoned" or result["attempt_id"] == target["active_attempt_id"]
                or recovered["status"]["execution_attempts"] != 13
                or recovered["status"]["infrastructure_failed_attempts"] != 1
                or len({r["worker_id"] for r in recovered["results"]}) < 2):
            raise RuntimeError("Forced failure was not recovered by a new, unique committed attempt")
        forced["after_recovery"] = recovered
        self.evidence["forced_failure"] = forced
        print("PASS: three active worker owners, SIGKILL + forced pod deletion, lease recovery, 12 unique results / 13 attempts", flush=True)

        self.cli("distributed", "export", "--batch-id", batch, "--output", "/tmp/kind-runs.jsonl")
        self.cli("validate-runs", "/tmp/kind-runs.jsonl")
        before = self.k("exec", "agentprobe-cli", "--", "cat", "/tmp/kind-runs.jsonl", quiet=True)
        (self.directory / "actual-runs.jsonl").write_text(before, encoding="utf-8")
        pvc = json.loads(self.k("get", "pvc", "postgres-data", "-o", "json", quiet=True))
        old_postgres = self.objects("pods", "agentprobe-postgres")[0]
        # Stop the sole database before replacement; RWO alone does not fence two pods on one node.
        self.k("scale", "deployment/postgres", "--replicas=0")
        self.k("wait", "--for=delete", "pod/" + old_postgres["metadata"]["name"], "--timeout=90s")
        self.k("scale", "deployment/postgres", "--replicas=1")
        self.k("rollout", "status", "deployment/postgres", "--timeout=120s")
        after_pvc = json.loads(self.k("get", "pvc", "postgres-data", "-o", "json", quiet=True))
        after_postgres = self.objects("pods", "agentprobe-postgres")[0]
        self.cli("distributed", "export", "--batch-id", batch, "--output", "/tmp/kind-after.jsonl")
        self.cli("validate-runs", "/tmp/kind-after.jsonl")
        after = self.k("exec", "agentprobe-cli", "--", "cat", "/tmp/kind-after.jsonl", quiet=True)
        if (before != after or pvc["metadata"]["uid"] != after_pvc["metadata"]["uid"]
                or old_postgres["metadata"]["uid"] == after_postgres["metadata"]["uid"]):
            raise RuntimeError("PostgreSQL persistent records changed across pod recreation")
        self.evidence["postgres_persistence"] = {"pvc_uid": pvc["metadata"]["uid"],
            "volume_name": pvc["spec"]["volumeName"], "old_pod_uid": old_postgres["metadata"]["uid"],
            "new_pod_uid": after_postgres["metadata"]["uid"], "identical_export": True,
            "results_after_recreation": self.inspect(batch)}
        print("PASS: PostgreSQL recreated with the same PVC and byte-identical validated result export", flush=True)

        self.k("scale", "deployment/worker", "--replicas=1")
        self.k("rollout", "status", "deployment/worker", "--timeout=120s")
        def single_ready():
            pods = self.objects("pods", "agentprobe-worker")
            return pods if len(pods) == 1 and not pods[0]["metadata"].get("deletionTimestamp") else None
        self.wait("one remaining worker", single_ready)
        graceful_batch = "kind-graceful-" + uuid.uuid4().hex[:8]
        self.cli("distributed", "submit", "--dataset", "/tmp/kind-demo.json", "--batch-id", graceful_batch)
        active = self.active(graceful_batch)[0]
        graceful_pod = active["owner"].removesuffix("-0")
        started = time.monotonic()
        self.k("delete", "pod", graceful_pod, "--wait=true", "--timeout=90s")
        elapsed = time.monotonic() - started
        drained = self.wait_batch(graceful_batch, 1)
        if (drained["status"]["execution_attempts"] != 1 or drained["results"][0]["attempt_id"] != active["active_attempt_id"]
                or drained["status"]["infrastructure_failed_attempts"]):
            raise RuntimeError("Graceful shutdown failed to drain the original attempt")
        self.evidence["graceful_shutdown"] = {"confirmed_active_task": active, "pod": graceful_pod,
                                               "delete_wall_seconds": elapsed, "after_drain": drained}
        print("PASS: normal pod deletion drained active work without recovery or a second attempt", flush=True)
        self.k("rollout", "status", "deployment/worker", "--timeout=120s")
        self.evidence["passed"] = True

    def save(self):
        (self.directory / "evidence.json").write_text(json.dumps(self.evidence, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cluster-name", default="agentprobe-" + uuid.uuid4().hex[:8])
    parser.add_argument("--keep-cluster", action="store_true", help="retain this new cluster for local exploration")
    options = parser.parse_args()
    if not all(shutil.which(name) for name in ("docker", "kind", "kubectl")):
        print("BLOCKED: install Docker, kind and kubectl, or use the real kind GitHub Actions job.", file=sys.stderr)
        return 2
    demo = Demonstration(options.cluster_name)
    try:
        demo.start()
        demo.demonstrate()
        print(f"PASS: actual kind acceptance; evidence at {demo.directory}")
        return 0
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError, KeyError, StopIteration) as exc:
        demo.evidence["passed"] = False
        print(f"kind acceptance failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        if isinstance(exc, subprocess.CalledProcessError):
            print(exc.stderr, file=sys.stderr)
        if demo.created:
            for arguments in (("get", "pods,pvc", "-o", "wide"), ("get", "events", "--sort-by=.lastTimestamp")):
                try:
                    print(demo.k(*arguments, quiet=True), file=sys.stderr)
                except subprocess.SubprocessError:
                    pass
        return 1
    finally:
        demo.save()
        if demo.created and not options.keep_cluster:
            demo.run(["kind", "delete", "cluster", "--name", demo.name], timeout=120)
        elif demo.created:
            print(f"Retained cluster {demo.name}; kubeconfig: {demo.kubeconfig}")


if __name__ == "__main__":
    raise SystemExit(main())
