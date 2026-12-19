import json
from pathlib import Path

import pytest

from agentprobe.contracts import RunRecord
from agentprobe.storage import RunStore
from agentprobe.storage import local


def example():
    return RunRecord.model_validate_json((Path(__file__).parents[2] / "docs/core/examples/run.json").read_text())


def test_export_retries_transient_permission_failure(tmp_path, monkeypatch):
    original = local.os.replace
    attempts = []

    def briefly_locked(source, target):
        attempts.append(1)
        if len(attempts) == 1:
            raise PermissionError("temporary file lock")
        return original(source, target)

    monkeypatch.setattr(local.os, "replace", briefly_locked)
    store = RunStore(tmp_path)
    store.save(example())
    assert len(attempts) == 2 and json.loads((tmp_path / "runs.jsonl").read_text())["run_id"] == example().run_id
    assert not list(tmp_path.glob(".runs-*.tmp"))
    store.close()


def test_failed_export_retains_committed_record_for_recovery(tmp_path, monkeypatch):
    store = RunStore(tmp_path)

    with monkeypatch.context() as patch:
        def disk_error(*args):
            raise OSError("export unavailable")

        patch.setattr(local.os, "replace", disk_error)
        with pytest.raises(OSError):
            store.save(example())
    assert store.load(example().run_id) == example()
    store.close()
    reopened = RunStore(tmp_path)
    reopened.export_jsonl()
    assert RunRecord.model_validate_json((tmp_path / "runs.jsonl").read_text()) == example()
    reopened.close()
