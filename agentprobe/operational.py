"""Small opt-in operational logger. Execution traces remain in RunRecord."""

import json
import logging
import math
import os
import re
import sys
from contextvars import ContextVar
from datetime import datetime, timezone

correlation = ContextVar("agentprobe_log_correlation", default={})
logger = logging.getLogger("agentprobe.operations")
logger.addHandler(logging.NullHandler())
logger.propagate = False
FIELDS = {"request_id", "batch_id", "logical_task_id", "attempt_id", "worker_id",
          "execution_status", "error_classification", "duration_ms", "http_status", "http_method",
          "route", "logical_tasks", "generation", "publication_pending"}


class JsonFormatter(logging.Formatter):
    def format(self, record):
        event = getattr(record, "event", "server_message")
        if not isinstance(event, str) or not re.fullmatch(r"[a-z_]{1,64}", event):
            event = "server_message"
        result = {"timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
                  "level": record.levelname, "event": event}
        for key in FIELDS:
            value = getattr(record, key, None)
            if isinstance(value, str):
                result[key] = value[:200]
            elif isinstance(value, (bool, int)) or isinstance(value, float) and math.isfinite(value):
                result[key] = value
        # Deliberately omit free-text messages, exception strings/tracebacks and arbitrary extras.
        return json.dumps(result, allow_nan=False, separators=(",", ":"))


def configure_json_logging(stream=None):
    if stream is None and any(getattr(handler, "agentprobe_json", False) for handler in logger.handlers):
        return
    handler = logging.StreamHandler(stream if stream is not None else sys.stdout)
    handler.agentprobe_json = True
    handler.setFormatter(JsonFormatter())
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)


def configure_from_env():
    if os.environ.get("AGENTPROBE_LOG_JSON") == "1":
        configure_json_logging()


def event(name, *, level=logging.INFO, **fields):
    values = {key: value for key, value in {**correlation.get(), **fields}.items() if key in FIELDS}
    logger.log(level, "", extra={"event": name, **values})
