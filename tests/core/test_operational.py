import io
import json
import logging

import pytest

from agentprobe.operational import JsonFormatter, configure_json_logging, correlation, event, logger


@pytest.fixture
def operational_logs():
    previous = logger.handlers[:], logger.level
    output = io.StringIO()
    configure_json_logging(output)
    yield output
    logger.handlers, logger.level = previous


def test_json_format_correlation_and_no_sensitive_extras(operational_logs):
    token = correlation.set({"request_id": "request-1"})
    try:
        event("execution_completed", batch_id="batch-1", logical_task_id="task-1", attempt_id="attempt-1",
              worker_id="worker-1", execution_status="agent_error", error_classification="adapter_failed",
              duration_ms=12.5, password="PRIVATE_PASSWORD", prompt="PRIVATE_PROMPT", rules="PRIVATE_RULES")
    finally:
        correlation.reset(token)
    record = json.loads(operational_logs.getvalue())
    assert record["request_id"] == "request-1" and record["batch_id"] == "batch-1"
    assert record["attempt_id"] == "attempt-1" and record["worker_id"] == "worker-1"
    assert record["logical_task_id"] == "task-1" and record["duration_ms"] == 12.5
    assert record["event"] == "execution_completed" and record["level"] == "INFO"
    assert record["timestamp"].endswith("+00:00")
    assert "PRIVATE_" not in operational_logs.getvalue()


def test_exception_messages_and_tracebacks_are_never_formatted():
    try:
        raise RuntimeError("postgresql://user:PRIVATE_PASSWORD@host/db")
    except RuntimeError:
        import sys
        record = logging.LogRecord("uvicorn.error", logging.ERROR, "", 0, "PRIVATE_PROMPT", (), sys.exc_info())
    data = JsonFormatter().format(record)
    assert "PRIVATE_" not in data and json.loads(data)["event"] == "server_message"
