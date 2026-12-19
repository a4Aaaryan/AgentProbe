import json
from pathlib import Path

from jsonschema import Draft202012Validator

from agentprobe.contracts import EvaluationCase, EvaluationResult, RunConfig, RunRecord, TraceEvent, Violation

ROOT = Path(__file__).parents[2] / "docs/core"


def test_published_schema_examples_and_model_agreement():
    run = json.loads((ROOT / "examples/run.json").read_text())
    examples = {
        EvaluationCase: json.loads((ROOT / "examples/case.json").read_text()),
        RunRecord: run,
        EvaluationResult: json.loads((ROOT / "examples/evaluation.json").read_text()),
        TraceEvent: run["trace_events"][0],
        RunConfig: run["run_config"],
        Violation: {"rule_id": "illustrative", "category": "state", "severity": "error",
                    "explanation": "Schema validation fixture"},
    }
    for model, example in examples.items():
        schema = json.loads((ROOT / "schemas" / f"{model.__name__}.json").read_text())
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(example)
        model.model_validate(example)
        # Generator output may vary across Pydantic versions; both schemas must
        # validate the frozen wire example without rewriting published artifacts.
        Draft202012Validator(model.model_json_schema()).validate(example)
