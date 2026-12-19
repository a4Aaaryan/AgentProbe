"""Portable case/record loading. Keep validation errors free of private input values."""

import json
from pathlib import Path

from pydantic import ValidationError

from agentprobe.contracts import EvaluationCase, RunRecord
from agentprobe.environments.retail import TOOLS, validate_state


def _reject_constant(value):
    raise ValueError("non-finite JSON number")


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=_reject_constant)


def _objects(path):
    path = Path(path)
    if path.suffix.lower() == ".jsonl":
        objects = []
        for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if line.strip():
                try:
                    objects.append(json.loads(line, parse_constant=_reject_constant))
                except ValueError as exc:
                    raise ValueError(f"invalid JSON at line {number}") from exc
        return objects
    value = load_json(path)
    return value if isinstance(value, list) else [value]


def _load(path, model):
    objects = _objects(path)
    if not objects:
        raise ValueError("input contains no records")
    try:
        return [model.model_validate(value) for value in objects]
    except ValidationError as exc:
        fields = sorted({".".join(str(p) for p in e["loc"]) or "root" for e in exc.errors()})
        raise ValueError("schema validation failed at " + ", ".join(fields)) from exc


def load_cases(path):
    cases = _load(path, EvaluationCase)
    if len({case.case_id for case in cases}) != len(cases):
        raise ValueError("duplicate case_id in dataset")
    for case in cases:
        if case.domain != "retail" or not set(case.available_tools) <= set(TOOLS):
            raise ValueError("execution supports the documented retail tools/domain only")
        try:
            validate_state(case.initial_state)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("invalid canonical retail initial_state") from exc
    return cases


def load_runs(path):
    return _load(path, RunRecord)
