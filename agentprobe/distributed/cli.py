"""Optional commands: importing this module does not import Redis or Psycopg."""

import asyncio
import json
import uuid
from pathlib import Path
from typing import Annotated

import typer

from agentprobe.contracts import RunConfig
from agentprobe.io import load_cases, load_json

app = typer.Typer(no_args_is_help=True, help="Offline Redis/PostgreSQL tasks and on-demand exports.")


def perform(operation):
    from agentprobe.operational import configure_from_env
    configure_from_env()
    try:
        # Psycopg async IO needs a selector loop on Windows, not Proactor.
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            return runner.run(operation())
    except ImportError:
        typer.echo('Distributed commands require installation with ".[distributed]".', err=True)
    except Exception as exc:
        # Driver errors/validation payloads can contain connection credentials/private cases.
        typer.echo(f"Distributed operation failed ({type(exc).__name__}). Check service health and input configuration.", err=True)
    raise typer.Exit(2)


@app.command("init")
def initialize():
    async def operation():
        from .settings import store_from_env, queue_from_env
        store, queue = store_from_env(), queue_from_env()
        try:
            await store.initialize()
            await queue.initialize()
        finally:
            await queue.close()
    perform(operation)
    typer.echo("Distributed storage and consumer group initialized.")


@app.command()
def submit(dataset: Annotated[Path, typer.Option()], batch_id: str | None = None,
           repeats: Annotated[int, typer.Option(min=1)] = 1, seed: int | None = None,
           agent_config: Path | None = None):
    batch_id = batch_id or str(uuid.uuid4())
    typer.echo(f"Batch ID: {batch_id}")  # Printed before IO so interrupted submissions can be retried.

    async def operation():
        from .models import make_tasks
        from .settings import namespace, store_from_env, queue_from_env
        config = RunConfig.model_validate(load_json(agent_config)) if agent_config else RunConfig(agent_config_id="reference-v1")
        if seed is not None:
            config.seed = seed
        tasks = make_tasks(batch_id, load_cases(dataset), config, repeats)
        store, queue = store_from_env(), queue_from_env()
        try:
            await store.initialize()
            await store.submit(tasks, namespace())
            await queue.initialize()
            published = await store.publish_pending(queue, batch_id=batch_id)
            return {"batch_id": batch_id, "logical_tasks": len(tasks), "published_messages": published}
        finally:
            await queue.close()
    typer.echo(json.dumps(perform(operation), sort_keys=True))


@app.command()
def publish(limit: Annotated[int, typer.Option(min=1)] = 1000):
    """Publish committed outbox entries after interrupted/failed Redis publication."""
    async def operation():
        from .settings import store_from_env, queue_from_env
        store, queue = store_from_env(), queue_from_env()
        try:
            await store.initialize()
            await queue.initialize()
            return await store.publish_pending(queue, limit=limit)
        finally:
            await queue.close()
    typer.echo(f"Published {perform(operation)} message(s).")


@app.command()
def worker(concurrency: Annotated[int, typer.Option(min=1)] = 1,
           idle_exit: Annotated[float | None, typer.Option(min=.01)] = None,
           worker_id: str | None = None):
    """Consume offline tasks; SIGINT/SIGTERM drains active work."""
    async def operation():
        from agentprobe.cli import shutdown_signals
        from .settings import store_from_env, queue_from_env
        from .worker import run_workers
        store, queue = store_from_env(), queue_from_env()
        stop = asyncio.Event()
        try:
            with shutdown_signals(stop):
                return await run_workers(store, queue, concurrency=concurrency,
                                         idle_exit_seconds=idle_exit, stop_event=stop, worker_id=worker_id)
        finally:
            await queue.close()
    typer.echo(json.dumps(perform(operation), sort_keys=True))


@app.command()
def status(batch_id: Annotated[str, typer.Option()]):
    async def operation():
        from .settings import store_from_env
        return await store_from_env().status(batch_id)
    typer.echo(json.dumps(perform(operation), sort_keys=True))


@app.command("export")
def export(batch_id: Annotated[str, typer.Option()], output: Annotated[Path, typer.Option()]):
    """Stream durable PostgreSQL results to portable JSONL on demand."""
    async def operation():
        from .settings import store_from_env
        return await store_from_env().export_jsonl(batch_id, output)
    typer.echo(f"Exported {perform(operation)} RunRecords to {output}")
