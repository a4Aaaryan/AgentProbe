"""Environment-only connection secrets. Never log connection objects or DSNs."""

import os
import re
from pathlib import Path


def password(name):
    path = os.environ.get(f"AGENTPROBE_{name}_PASSWORD_FILE")
    return Path(path).read_text(encoding="utf-8").strip() if path else os.environ.get(f"AGENTPROBE_{name}_PASSWORD")


def namespace():
    value = os.environ.get("AGENTPROBE_QUEUE_NAMESPACE", "local")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("invalid queue namespace")
    return value


def store_from_env():
    from .store import PostgresStore
    from .recovery import RecoveryPolicy
    from dataclasses import fields
    defaults = RecoveryPolicy()
    policy = RecoveryPolicy(**{field.name: field.type(
        os.environ.get("AGENTPROBE_DIST_" + field.name.upper(), getattr(defaults, field.name)))
        for field in fields(defaults)})
    dsn = os.environ.get("AGENTPROBE_POSTGRES_DSN", "")
    if dsn:
        return PostgresStore(dsn, policy=policy)
    return PostgresStore("", policy=policy, host=os.environ.get("AGENTPROBE_POSTGRES_HOST", "localhost"),
                         port=int(os.environ.get("AGENTPROBE_POSTGRES_PORT", "5432")),
                         user=os.environ.get("AGENTPROBE_POSTGRES_USER", "agentprobe"),
                         dbname=os.environ.get("AGENTPROBE_POSTGRES_DB", "agentprobe"),
                         password=password("POSTGRES"))


def queue_from_env():
    from redis.asyncio import Redis
    from .queue import RedisQueue
    url = os.environ.get("AGENTPROBE_REDIS_URL")
    options = {"decode_responses": True, "socket_connect_timeout": 5, "socket_timeout": 5}
    client = Redis.from_url(url, **options) if url else Redis(
        host=os.environ.get("AGENTPROBE_REDIS_HOST", "localhost"),
        port=int(os.environ.get("AGENTPROBE_REDIS_PORT", "6379")),
        password=password("REDIS"), **options)
    return RedisQueue(client, namespace())
