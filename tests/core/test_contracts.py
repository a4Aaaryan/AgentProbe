import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentprobe.contracts import (
    EvaluationCase, EvaluationResult, RunConfig, RunRecord, TraceEvent, TrajectoryRule,
)

EXAMPLES = Path(__file__).parents[2] / "docs/core/examples"


@pytest.mark.parametrize("name,model", [
    ("case", EvaluationCase), ("run", RunRecord), ("evaluation", EvaluationResult),
    ("executed-run", RunRecord),
])
def test_complete_examples_round_trip(name, model):
    obj = model.model_validate_json((EXAMPLES / f"{name}.json").read_text())
    assert model.model_validate_json(obj.model_dump_json()) == obj


def test_versions_and_extra_fields_rejected():
    with pytest.raises(ValidationError):
        RunConfig(agent_config_id="a", schema_version="2.0")
    with pytest.raises(ValidationError):
        RunConfig(agent_config_id="a", unexpected=True)


def test_unknown_cost_and_tokens_remain_null():
    run = RunRecord.model_validate_json((EXAMPLES / "run.json").read_text())
    assert run.token_usage is None and run.estimated_cost is None
    assert json.loads(run.model_dump_json())["estimated_cost"] is None


def test_ordering_and_run_identity():
    data = json.loads((EXAMPLES / "run.json").read_text())
    data["trace_events"][1]["sequence_number"] = 0
    with pytest.raises(ValidationError):
        RunRecord.model_validate(data)
    data["trace_events"][1]["sequence_number"] = 1
    data["trace_events"][1]["run_id"] = "another"
    with pytest.raises(ValidationError):
        RunRecord.model_validate(data)


def test_mutation_requires_independent_snapshots():
    with pytest.raises(ValidationError):
        TraceEvent(run_id="r", case_id="c", event_id="e", sequence_number=0,
                   timestamp=datetime.now(timezone.utc), elapsed_ms=0,
                   event_type="state_mutation", invocation_id="i")


@pytest.mark.parametrize("rule", [
    {"kind": "dependency"}, {"kind": "field_equality"},
    {"kind": "count"}, {"kind": "count", "min_count": 2, "max_count": 1},
])
def test_incoherent_rules_rejected(rule):
    with pytest.raises(ValidationError):
        TrajectoryRule(rule_id="bad", event={}, **rule)


def test_private_rules_are_typed_and_permissions_are_bounded():
    data = json.loads((EXAMPLES / "case.json").read_text())
    data["trajectory_rules"] = ["eval('untrusted')"]
    with pytest.raises(ValidationError):
        EvaluationCase.model_validate(data)
    data["trajectory_rules"] = []
    data["permissions"]["allowed_tools"] = ["secret_tool"]
    with pytest.raises(ValidationError):
        EvaluationCase.model_validate(data)


def test_inconsistent_evaluation_rejected():
    with pytest.raises(ValidationError):
        EvaluationResult(run_id="r", case_id="c", grader_version="v1",
                         evaluation_status="completed", strict_pass=True,
                         critical_violation=True)
