"""Focused HTTP boundary tests. Real transport/services are tested by docker/verify_api.py."""

import io
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("psycopg")
pytest.importorskip("redis")

from fastapi.testclient import TestClient
from psycopg import OperationalError

from agentprobe.api.app import create_app
from agentprobe.contracts import RunRecord
from agentprobe.distributed.errors import BatchConflict, BatchNotFound
from agentprobe.operational import configure_json_logging, logger


@pytest.fixture
def http_api():
    store, queue = AsyncMock(), AsyncMock()
    queue.namespace = "test"
    store.status.return_value = {"batch_id": "demo", "states": {"pending": 2, "running": 1, "completed": 1},
        "total_tasks": 4, "execution_attempts": 2, "finished": False, "infrastructure_failed_attempts": 0,
        "committed_results": 1}
    store.publish_pending.return_value = 1
    store.results_page.return_value = ([], None)
    previous = logger.handlers[:], logger.level
    logs = io.StringIO()
    configure_json_logging(logs)
    try:
        with TestClient(create_app(store=store, queue=queue)) as client:
            yield client, store, queue, logs
    finally:
        logger.handlers, logger.level = previous


def payload(case, **updates):
    return {"batch_id": "demo", "cases": [case.model_dump(mode="json")], **updates}


def test_valid_submission_and_swagger(http_api, case):
    client, store, queue, logs = http_api
    response = client.post("/batches", json=payload(case))
    assert response.status_code == 202
    assert response.json() == {"batch_id": "demo", "total_logical_tasks": 1, "publication_pending": False, "published_messages": 1}
    store.submit.assert_awaited_once()
    tasks, namespace = store.submit.await_args.args
    assert len(tasks) == 1 and namespace == queue.namespace
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").json()["paths"]["/batches"]["post"]["responses"]["202"]
    record = next(json.loads(line) for line in logs.getvalue().splitlines() if json.loads(line).get("route") == "/batches")
    assert response.headers["x-request-id"] == record["request_id"]
    assert record["http_status"] == 202 and record["duration_ms"] >= 0


@pytest.mark.parametrize("updates", [
    {"repetitions": 0}, {"repetitions": 21}, {"repetitions": "2"}, {"cases": []},
    {"dataset_path": "C:/PRIVATE_PASSWORD/cases.json"}, {"batch_id": "../private"},
    {"config": {"agent_config_id": "bad", "allow_paid": True}},
    {"config": {"agent_config_id": "bad", "provider": "hosted"}},
    {"config": {"agent_config_id": "bad", "api_spending_limit": 1}},
])
def test_invalid_inputs_and_paid_execution_are_rejected(http_api, case, updates):
    client, store, _, logs = http_api
    response = client.post("/batches", json=payload(case, **updates))
    assert response.status_code == 422 and response.json()["code"] == "invalid_request"
    store.submit.assert_not_awaited()
    assert "PRIVATE_PASSWORD" not in response.text + logs.getvalue()


def test_total_tasks_and_duplicate_case_bounds(http_api, case):
    client, store, _, _ = http_api
    cases = [case.model_copy(update={"case_id": str(i)}).model_dump(mode="json") for i in range(11)]
    assert client.post("/batches", json=payload(case, cases=cases, repetitions=20)).status_code == 422
    assert client.post("/batches", json=payload(case, cases=[case.model_dump(mode="json")] * 2)).status_code == 422
    store.submit.assert_not_awaited()
    malformed = case.model_dump(mode="json")
    del malformed["initial_state"]["products"]["product-1"]["price_minor"]
    assert client.post("/batches", json=payload(case, cases=[malformed])).status_code == 422


def test_duplicate_submission_and_conflict_mapping(http_api, case):
    client, store, _, _ = http_api
    assert client.post("/batches", json=payload(case)).status_code == 202
    store.publish_pending.return_value = 0
    assert client.post("/batches", json=payload(case)).json()["published_messages"] == 0
    store.submit.side_effect = BatchConflict("PRIVATE_PASSWORD")
    response = client.post("/batches", json=payload(case))
    assert response.status_code == 409 and "PRIVATE_PASSWORD" not in response.text


@pytest.mark.parametrize("path", ["/batches/missing", "/batches/missing/results"])
def test_unknown_batch_handling(http_api, path):
    client, store, _, _ = http_api
    store.status.side_effect = BatchNotFound("PRIVATE_PASSWORD")
    store.results_page.side_effect = BatchNotFound("PRIVATE_PASSWORD")
    assert client.get(path).status_code == 404


def test_workflow_counts_and_exhausted_completion(http_api):
    client, store, _, _ = http_api
    body = client.get("/batches/demo").json()
    assert body["pending"] == 2 and body["running"] == 1 and body["completed"] == 1
    assert not body["batch_complete"] and body["state"] == "running"
    store.status.return_value.update(states={"completed": 3, "exhausted": 1}, finished=True,
                                     execution_attempts=6, infrastructure_failed_attempts=3, committed_results=3)
    body = client.get("/batches/demo").json()
    assert body["batch_complete"] and body["state"] == "completed_with_exhausted_tasks"
    assert body["infrastructure_failures"] == 3 and body["execution_attempts"] == 6 and body["exhausted"] == 1


def test_partial_completed_results_and_pagination(http_api):
    client, store, _, _ = http_api
    run = RunRecord.model_validate_json((Path(__file__).parents[3] / "docs/core/examples/executed-run.json").read_text())
    store.results_page.return_value = ([run], "a" * 64)
    response = client.get("/batches/demo/results?limit=1")
    body = response.json()
    assert response.status_code == 200 and not body["batch_complete"]
    assert RunRecord.model_validate(body["items"][0]) == run
    assert body["next_cursor"] == "a" * 64
    client.get("/batches/demo/results?limit=2&cursor=" + "a" * 64)
    store.results_page.assert_awaited_with("demo", "test", limit=2, after="a" * 64)
    store.status.return_value["finished"] = True
    store.results_page.return_value = ([run], None)
    assert client.get("/batches/demo/results").json()["batch_complete"]
    assert client.get("/batches/demo/results?limit=21").status_code == 422
    assert client.get("/batches/demo/results?limit=0").status_code == 422
    assert client.get("/batches/demo/results?cursor=PRIVATE_PASSWORD").status_code == 422


def test_dependencies_and_internal_errors_never_expose_credentials(http_api, case):
    client, store, queue, logs = http_api
    store.initialize.side_effect = OperationalError("postgresql://user:PRIVATE_PASSWORD@host/db")
    assert client.get("/batches/demo").status_code == 503
    health = client.get("/health")
    assert health.status_code == 503 and not health.json()["postgres"]
    store.initialize.side_effect = RuntimeError("PRIVATE_PASSWORD internal traceback")
    response = client.get("/batches/demo")
    assert response.status_code == 500
    assert "PRIVATE_PASSWORD" not in response.text + logs.getvalue()
    store.initialize.side_effect = None
    queue.initialize.side_effect = OperationalError("PRIVATE_PASSWORD")
    accepted = client.post("/batches", json=payload(case))
    assert accepted.status_code == 202 and accepted.json()["publication_pending"]
    assert accepted.json()["published_messages"] is None
    queue.client.ping.side_effect = OperationalError("PRIVATE_PASSWORD")
    assert client.get("/health").status_code == 503
    assert "PRIVATE_PASSWORD" not in logs.getvalue()


def test_body_size_and_chunked_size_bound_before_validation(http_api):
    client, store, _, logs = http_api
    assert client.post("/batches", content=b"x" * (1024 * 1024 + 1)).status_code == 413
    chunks = (b"x" * 65536 for _ in range(17))
    assert client.post("/batches", content=chunks).status_code == 413
    store.submit.assert_not_awaited()
    assert "xxxxxxxx" not in logs.getvalue()
