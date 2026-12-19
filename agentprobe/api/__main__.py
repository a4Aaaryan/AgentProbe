"""Local-only default server; FastAPI/Uvicorn remain optional."""

import argparse
import asyncio
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    try:
        import uvicorn
        from .app import create_app
    except ImportError:
        print('API requires installation with ".[api]".', file=sys.stderr)
        return 2
    from agentprobe.operational import configure_json_logging
    configure_json_logging()
    # Server messages use the same allowlisted formatter; access URLs/query strings are not logged.
    config = {"version": 1, "disable_existing_loggers": False,
              "formatters": {"safe": {"()": "agentprobe.operational.JsonFormatter"}},
              "handlers": {"console": {"class": "logging.StreamHandler", "stream": "ext://sys.stdout", "formatter": "safe"}},
              "loggers": {"uvicorn": {"handlers": ["console"], "level": "INFO", "propagate": False},
                          "uvicorn.error": {"handlers": ["console"], "level": "INFO", "propagate": False},
                          "uvicorn.access": {"handlers": [], "propagate": False}}}
    server = uvicorn.Server(uvicorn.Config(create_app(), host=options.host, port=options.port,
                            access_log=False, log_config=config, loop="asyncio",
                            limit_concurrency=16, timeout_keep_alive=5))
    # Psycopg async connections require SelectorEventLoop on Windows as in the CLI.
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(server.serve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
