import json
from pathlib import Path

from typer.testing import CliRunner

from agentprobe.cli import app
from agentprobe.io import load_cases, load_runs

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "examples/retail_agent"
runner = CliRunner()


def test_validate_smoke_json_and_jsonl(tmp_path):
    result = runner.invoke(app, ["validate-dataset", str(FIXTURES / "smoke.json")])
    assert result.exit_code == 0, result.output
    assert "3 case(s)" in result.output
    path = tmp_path / "cases.jsonl"
    path.write_text("\n".join(c.model_dump_json() for c in load_cases(FIXTURES / "smoke.json")))
    assert runner.invoke(app, ["validate-dataset", str(path)]).exit_code == 0


def test_batch_repeats_seeds_and_persistence(tmp_path):
    result = runner.invoke(app, ["run", "--dataset", str(FIXTURES / "smoke.json"),
                                 "--output-dir", str(tmp_path), "--repeats", "2",
                                 "--concurrency", "2", "--seed", "41"])
    assert result.exit_code == 0, result.output
    runs = load_runs(tmp_path / "runs.jsonl")
    assert len(runs) == 6 and {r.seed for r in runs} == {41, 42}
    assert all(r.execution_status == "completed" for r in runs)
    assert {r.repetition_index for r in runs} == {0, 1}
    cancelled = [r for r in runs if r.case_id == "smoke-order-cancel"]
    assert all(r.final_state["inventory"] == r.initial_state["inventory"] for r in cancelled)
    assert runner.invoke(app, ["validate-runs", str(tmp_path / "runs.jsonl")]).exit_code == 0
    # A second invocation reopens the index and preserves prior records.
    result = runner.invoke(app, ["run", "--dataset", str(FIXTURES / "order.json"), "--output-dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert len(load_runs(tmp_path / "runs.jsonl")) == 7


def test_config_and_fault_override(tmp_path):
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"agent_config_id": "configured", "seed": 7, "concurrency": 3}))
    result = runner.invoke(app, ["run", "--dataset", str(FIXTURES / "order.json"),
                                 "--agent-config", str(config), "--seed", "12",
                                 "--fault-schedule", str(FIXTURES / "lost-response.json"),
                                 "--output-dir", str(tmp_path / "out")])
    assert result.exit_code == 0, result.output
    run = load_runs(tmp_path / "out/runs.jsonl")[0]
    assert run.seed == 12 and run.agent_config_id == "configured"
    assert len(run.final_state["orders"]) == 1
    assert sum(e.event_type == "retry" for e in run.trace_events) == 1


def test_timeout_has_record_and_nonzero_exit(tmp_path):
    faults = tmp_path / "slow.json"
    faults.write_text(json.dumps({"schedule": [{"fault_id": "slow", "kind": "delay", "delay_ms": 1000}]}))
    result = runner.invoke(app, ["run", "--dataset", str(FIXTURES / "order.json"),
                                 "--fault-schedule", str(faults), "--timeout", ".01",
                                 "--output-dir", str(tmp_path / "out")])
    assert result.exit_code == 1, result.output
    assert load_runs(tmp_path / "out/runs.jsonl")[0].execution_status == "timed_out"


def test_invalid_inputs_do_not_echo_private_values(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"case_id": "PRIVATE_SENTINEL", "schema_version": "2.0"}')
    result = runner.invoke(app, ["validate-dataset", str(path)])
    assert result.exit_code == 2 and "PRIVATE_SENTINEL" not in result.output
    path.write_text("[]")
    assert runner.invoke(app, ["validate-dataset", str(path)]).exit_code == 2
    cases = load_cases(FIXTURES / "smoke.json")
    path.write_text(json.dumps([cases[0].model_dump(mode="json")] * 2))
    assert runner.invoke(app, ["validate-dataset", str(path)]).exit_code == 2
    assert runner.invoke(app, ["run", "--dataset", str(FIXTURES / "smoke.json"), "--concurrency", "0"]).exit_code == 2


def test_live_cli_requires_explicit_opt_in(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTPROBE_API_KEY", raising=False)
    result = runner.invoke(app, ["run", "--dataset", str(FIXTURES / "smoke.json"),
                                 "--agent", "llm", "--output-dir", str(tmp_path / "out")])
    assert result.exit_code == 2 and "--allow-paid" in result.output
    assert not (tmp_path / "out").exists()
