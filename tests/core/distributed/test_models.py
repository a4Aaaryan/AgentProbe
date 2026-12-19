import subprocess
import sys

import pytest

from agentprobe.contracts import RunConfig
from agentprobe.distributed.models import TaskSpec, make_tasks


def test_explicit_identity_and_intentional_batches(case):
    config = RunConfig(agent_config_id="reference-a", seed=41)
    first = make_tasks("benchmark-a", [case], config, repeats=2)
    same = make_tasks("benchmark-a", [case], config, repeats=2)
    second = make_tasks("benchmark-b", [case], config, repeats=2)
    changed = make_tasks("benchmark-a", [case], RunConfig(agent_config_id="reference-a", seed=42), repeats=2)
    assert [t.task_id for t in first] == [t.task_id for t in same]
    assert len({t.task_id for t in first + second + changed}) == 6
    assert {t.repetition_index for t in first} == {0, 1}
    assert first[0].configuration_fingerprint == first[1].configuration_fingerprint
    assert TaskSpec.model_validate_json(first[0].model_dump_json()) == first[0]


def test_attempt_identity_is_separate_and_seed_is_derived(case):
    task = make_tasks("batch", [case], RunConfig(agent_config_id="a", seed=4), repeats=2)[1]
    a = task.execution_config("attempt-a", 1, "worker-a")
    b = task.execution_config("attempt-b", 2, "worker-b")
    assert a.seed == b.seed == 5
    assert a.metadata["distributed"]["logical_task_id"] == b.metadata["distributed"]["logical_task_id"] == task.task_id
    assert a.metadata["distributed"]["attempt_id"] != b.metadata["distributed"]["attempt_id"]


@pytest.mark.parametrize("config", [
    RunConfig(agent_config_id="paid", allow_paid=True),
    RunConfig(agent_config_id="provider", provider="compatible"),
    RunConfig(agent_config_id="limit", api_spending_limit=.1),
])
def test_paid_distributed_execution_is_rejected(case, config):
    with pytest.raises(ValueError, match="disabled"):
        make_tasks("batch", [case], config)


def test_standalone_cli_does_not_import_optional_drivers():
    code = """
import builtins
real = builtins.__import__
def guarded(name, *args, **kwargs):
    if name.split('.')[0] in {'redis', 'psycopg', 'fastapi', 'uvicorn'}:
        raise ImportError('optional driver blocked')
    return real(name, *args, **kwargs)
builtins.__import__ = guarded
from agentprobe.cli import app
from typer.testing import CliRunner
assert CliRunner().invoke(app, ['--help']).exit_code == 0
"""
    subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
