"""Execution-only CLI. No grading engine or distributed services are imported."""

from __future__ import annotations

import asyncio
import os
import signal
from collections import Counter
from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from agentprobe.adapters import ReferenceAgent
from agentprobe.contracts import FaultConfig, PricingConfig, RunConfig
from agentprobe.engine import run_batch
from agentprobe.io import load_cases, load_json, load_runs
from agentprobe.storage import RunStore
from agentprobe.provenance import fingerprint
from agentprobe.distributed.cli import app as distributed_app

app = typer.Typer(no_args_is_help=True, help="Execute agents and export replayable RunRecords.")
app.add_typer(distributed_app, name="distributed")


class Agent(str, Enum):
    reference = "reference"
    llm = "llm"


class Variant(str, Enum):
    basic = "basic"
    improved = "improved"
    safeguarded = "safeguarded"


@contextmanager
def shutdown_signals(stop_event):
    """Portable main-thread signal handlers. Finish active runs; stop taking jobs."""
    loop = asyncio.get_running_loop()
    previous = {}

    def stop(signum, frame):
        loop.call_soon_threadsafe(stop_event.set)

    try:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous[signum] = signal.signal(signum, stop)
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def fail(message):
    typer.echo(message, err=True)
    raise typer.Exit(2)


@app.command("validate-dataset")
def validate_dataset(path: Path):
    """Validate a case JSON object/array or JSONL, including retail initial state."""
    try:
        cases = load_cases(path)
    except (OSError, ValueError) as exc:
        fail(f"Invalid dataset: {exc}")
    typer.echo(f"Valid dataset: {len(cases)} case(s)")


@app.command("validate-runs")
def validate_runs(path: Path):
    """Check complete exported RunRecords against the frozen v1 models."""
    try:
        runs = load_runs(path)
    except (OSError, ValueError) as exc:
        fail(f"Invalid RunRecords: {exc}")
    typer.echo(f"Valid RunRecords: {len(runs)}")


@app.command()
def run(
    dataset: Annotated[Path, typer.Option("--dataset", help="JSON/JSONL core cases")],
    agent: Agent = Agent.reference,
    agent_config: Annotated[Path | None, typer.Option(help="RunConfig JSON file")] = None,
    variant: Variant = Variant.basic,
    repeats: Annotated[int, typer.Option(min=1)] = 1,
    seed: int | None = None,
    concurrency: Annotated[int | None, typer.Option(min=1)] = None,
    timeout: Annotated[float | None, typer.Option(min=.001)] = None,
    fault_schedule: Annotated[Path | None, typer.Option(help="FaultConfig JSON file")] = None,
    output_dir: Annotated[Path, typer.Option(envvar="AGENTPROBE_OUTPUT_DIR")] = Path("runs"),
    model: str | None = None,
    spending_limit: Annotated[float | None, typer.Option(min=.000000001)] = None,
    allow_paid: Annotated[bool, typer.Option(help="Explicit opt-in for this live batch")] = False,
    pricing: Annotated[Path | None, typer.Option(help="PricingConfig JSON file")] = None,
    base_url: Annotated[str, typer.Option(envvar="AGENTPROBE_BASE_URL")] = "https://api.openai.com/v1",
    max_input_tokens: Annotated[int, typer.Option(min=1)] = 32768,
    max_output_tokens: Annotated[int, typer.Option(min=1)] = 512,
    input_token_margin: Annotated[int, typer.Option(min=0)] = 512,
    requests_per_minute: Annotated[int, typer.Option(min=1, envvar="AGENTPROBE_REQUESTS_PER_MINUTE")] = 60,
    tokens_per_minute: Annotated[int, typer.Option(min=1, envvar="AGENTPROBE_TOKENS_PER_MINUTE")] = 100000,
    max_rate_wait: Annotated[float, typer.Option(min=0)] = 60.0,
):
    """Run a single case or batch. Results are saved as each execution finishes."""
    try:
        cases = load_cases(dataset)
        config_data = load_json(agent_config) if agent_config else {
            "agent_config_id": "reference-v1" if agent == Agent.reference else f"llm-{variant.value}",
            "provider": "offline" if agent == Agent.reference else "compatible",
        }
        if not isinstance(config_data, dict):
            raise ValueError("RunConfig must be a JSON object")
        config_data = dict(config_data)
        for name, value in {"seed": seed, "concurrency": concurrency, "timeout_seconds": timeout,
                            "model": model, "api_spending_limit": spending_limit}.items():
            if value is not None:
                config_data[name] = value
        if fault_schedule:
            config_data["faults"] = FaultConfig.model_validate(load_json(fault_schedule)).model_dump()
        if pricing:
            config_data["pricing"] = PricingConfig.model_validate(load_json(pricing)).model_dump()
        config_data["allow_paid"] = allow_paid
        config = RunConfig.model_validate(config_data)
        config.metadata["provenance"] = {"dataset_fingerprint": fingerprint([c.model_dump(mode="json") for c in cases]),
                                         "dataset_fingerprint_scope": "complete_input_dataset"}
    except ValidationError:
        fail("Invalid run, pricing or fault configuration; check the v1 schema.")
    except (OSError, ValueError) as exc:
        fail(f"Invalid input: {exc}")

    if agent == Agent.llm:
        if (not allow_paid or not config.api_spending_limit or not config.pricing
                or not config_data.get("model") or config.model == "reference"):
            fail("LLM execution requires --allow-paid, a model, pricing and a spending limit.")
        api_key = os.environ.get("AGENTPROBE_API_KEY")
        if not api_key:
            fail("LLM execution requires AGENTPROBE_API_KEY.")
        from agentprobe.adapters.live import LiveAdapter
        from agentprobe.engine.limits import LocalGovernor

        governor = LocalGovernor(config.api_spending_limit, requests_per_minute, tokens_per_minute, max_rate_wait)

        def factory():
            return LiveAdapter(config, api_key, base_url, variant=variant.value, governor=governor,
                               max_input_tokens=max_input_tokens, max_output_tokens=max_output_tokens,
                               input_token_margin=input_token_margin)
    else:
        factory = ReferenceAgent

    async def execute():
        stop = asyncio.Event()
        store = RunStore(output_dir)
        try:
            # Repairs a missing/stale JSONL export from the durable SQLite index.
            store.export_jsonl()
            with shutdown_signals(stop):
                typer.echo(f"Executing {len(cases) * repeats} run(s); results are saved as runs finish.")
                runs = await run_batch(cases, factory, config, repeats,
                                       on_result=store.save, stop_event=stop)
            return runs, stop.is_set()
        finally:
            store.close()

    try:
        runs, stopped = asyncio.run(execute())
    except Exception as exc:
        fail(f"Execution or result persistence failed ({type(exc).__name__}). "
             "Durable records may remain in the output directory.")
    counts = Counter(run.execution_status.value for run in runs)
    typer.echo(f"Saved {len(runs)}/{len(cases) * repeats} RunRecords to {output_dir / 'runs.jsonl'}")
    typer.echo("Execution statuses: " + ", ".join(f"{key}={value}" for key, value in sorted(counts.items())))
    if stopped:
        typer.echo("Shutdown requested: active runs drained; unstarted runs were not executed.", err=True)
        raise typer.Exit(130)
    if any(key != "completed" for key in counts):
        raise typer.Exit(1)


def main():
    app()


if __name__ == "__main__":
    main()
