"""POSIX container shutdown: SIGTERM drains active work and preserves JSONL."""

import json
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from queue import Queue

import pytest

from agentprobe.io import load_runs


@pytest.mark.skipif(os.name == "nt", reason="Windows terminate() is an unconditional kill, not POSIX SIGTERM")
def test_cli_sigterm_drains_without_starting_entire_batch(tmp_path):
    root = Path(__file__).parents[2]
    faults = tmp_path / "faults.json"
    faults.write_text(json.dumps({"schedule": [{"fault_id": "delay", "kind": "delay", "delay_ms": 150}]}))
    process = subprocess.Popen([
        sys.executable, "-m", "agentprobe", "run", "--dataset", str(root / "examples/retail_agent/order.json"),
        "--repeats", "100", "--concurrency", "2", "--fault-schedule", str(faults),
        "--timeout", "2", "--output-dir", str(tmp_path / "out"),
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        lines = Queue()
        threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True).start()
        ready = lines.get(timeout=20)
        assert "Executing 100" in ready
        process.send_signal(signal.SIGTERM)
        _, stderr = process.communicate(timeout=15)
        assert process.returncode == 130, stderr
        path = tmp_path / "out/runs.jsonl"
        # Signal may arrive before the first job starts; an empty export is valid.
        runs = load_runs(path) if path.read_text().strip() else []
        assert len(runs) <= 2
        assert all(r.execution_status == "completed" for r in runs)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
