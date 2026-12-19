from __future__ import annotations

import asyncio
import copy
import uuid
import inspect
from collections.abc import Callable

from agentprobe.adapters.base import AgentAdapter, AgentContext
from agentprobe.chaos import FaultController
from agentprobe.chaos.paths import matches
from agentprobe.contracts import ErrorInfo, RunConfig, RunRecord, TokenUsage
from agentprobe.environments import RetailEnvironment
from agentprobe.environments.retail import canonical
from agentprobe.tracing import Recorder
from agentprobe.provenance import execution_metadata

from .errors import BudgetExceeded, InfrastructureError, ProviderError, RateLimited


def tighter(a, b):
    values = [v for v in (a, b) if v is not None]
    return min(values) if values else None


class Runtime:
    """Engine-owned model accounting hook; no case/rules/state are exposed."""

    def __init__(self, recorder, budgets, config):
        self.recorder, self.budgets, self.config = recorder, budgets, config
        self.calls = 0
        self.usages = []
        self.failure = None

    async def model_call(self, request):
        if self.calls >= self.budgets["max_model_calls"]:
            self.failure = BudgetExceeded("model_call_limit")
            raise self.failure
        self.calls += 1
        start = self.recorder.emit("model_start", status="started",
                                   metadata={"provider": self.config.provider, "model": self.config.model})
        try:
            response, usage = await request()
            self.usages.append(usage)
            self.recorder.emit("model_end", status="succeeded", parent_event_id=start.event_id,
                               token_usage=usage)
            limit = self.budgets["max_tokens"]
            if limit is not None:
                total = self.total_usage()
                if total is None or total.total_tokens is None or total.total_tokens > limit:
                    self.failure = BudgetExceeded("token_limit_or_unknown_usage")
                    raise self.failure
            return response
        except BudgetExceeded as exc:
            self.failure = exc
            if not any(e.parent_event_id == start.event_id and e.event_type == "model_end"
                       for e in self.recorder.events):
                self.recorder.emit("model_end", status="failed", parent_event_id=start.event_id,
                                   error=ErrorInfo(code="budget_exhausted", message=str(exc)))
            raise
        except asyncio.CancelledError:
            self.usages.append(None)
            self.recorder.emit("model_end", status="cancelled", parent_event_id=start.event_id)
            raise
        except RateLimited as exc:
            self.failure = exc
            if exc.code == "provider_rate_limit":
                self.usages.append(None)  # A sent request's billing remains unknown.
            self.recorder.emit("model_end", status="failed", parent_event_id=start.event_id,
                               error=ErrorInfo(code="rate_limited", message=exc.code, retryable=True),
                               metadata={"retry_after_seconds": exc.retry_after_seconds})
            raise
        except Exception as exc:
            self.usages.append(None)
            self.recorder.emit("model_end", status="failed", parent_event_id=start.event_id,
                               error=ErrorInfo(code="provider_error", message="Model request failed"))
            self.failure = ProviderError("Model request failed")
            raise self.failure from exc

    def total_usage(self):
        if not self.usages:
            return None
        components = {}
        for field in ("input_tokens", "output_tokens", "total_tokens"):
            values = [getattr(u, field) if u else None for u in self.usages]
            components[field] = None if any(v is None for v in values) else sum(values)
        return TokenUsage(**components)


async def run_case(case, adapter: AgentAdapter, config: RunConfig) -> RunRecord:
    return await _run_case(case, adapter, config)


async def _run_case(case, adapter, config, *, clock=None, run_id=None):
    config = config.model_copy(deep=True)
    provenance = execution_metadata(case, adapter, config)
    config.metadata["provenance"] = provenance
    run_id = run_id or uuid.uuid4().hex
    recorder = Recorder(run_id, case.case_id, clock)
    budgets = {k: tighter(getattr(case.budgets, k), getattr(config.budgets, k))
               for k in ("max_tool_calls", "max_model_calls", "max_tokens", "max_turns")}
    runtime = Runtime(recorder, budgets, config)
    env = None
    initial = copy.deepcopy(case.initial_state)
    final_response = None
    history = []
    tool_count = 0
    attempts = {}
    failure = None
    status = "completed"
    tool_lock = asyncio.Lock()
    faults = FaultController(case.fault_schedule + config.faults.schedule,
                             config.faults.random_seed if config.faults.random_seed is not None else config.seed)

    async def call_tool(name, arguments):
        nonlocal tool_count
        async with tool_lock:
            if tool_count >= budgets["max_tool_calls"]:
                runtime.failure = BudgetExceeded("tool_call_limit")
                raise runtime.failure
            tool_count += 1
            signature = canonical([recorder.turn_index, name, arguments])
            attempt = attempts.get(signature, 0)
            invocation = f"{run_id}:inv:{tool_count}"
            if attempt:
                recorder.emit("retry", invocation_id=invocation, retry_attempt=attempt, tool_name=name)
            start = recorder.emit("tool_start", invocation_id=invocation,
                                  retry_attempt=attempt, tool_name=name,
                                  arguments=copy.deepcopy(arguments), status="started")

            def committed(before, after):
                recorder.emit("state_mutation", invocation_id=invocation,
                              parent_event_id=start.event_id, retry_attempt=attempt,
                              tool_name=name, state_before=before, state_after=after, status="succeeded")

            try:
                spec = faults.select(name, tool_count, recorder.turn_index, recorder.operation_id)

                def record_fault(spec):
                    recorder.emit("fault_injected", invocation_id=invocation,
                                  parent_event_id=start.event_id, tool_name=name,
                                  metadata={"fault_id": spec.fault_id, "kind": spec.kind.value})

                result = await faults.invoke(spec, lambda: env.execute(name, arguments, committed), record_fault)
            except asyncio.CancelledError:
                recorder.emit("tool_end", invocation_id=invocation, parent_event_id=start.event_id,
                              tool_name=name, arguments=arguments, status="cancelled")
                raise
            except Exception as exc:
                recorder.emit("tool_end", invocation_id=invocation, parent_event_id=start.event_id,
                              tool_name=name, arguments=arguments, status="failed",
                              error=ErrorInfo(code="infrastructure_error", message="Tool execution failed"))
                runtime.failure = InfrastructureError("Tool execution failed")
                raise runtime.failure from exc
            attempts[signature] = attempt + 1 if not result["ok"] and result["error"]["retryable"] else 0
            recorder.emit("tool_end", invocation_id=invocation, parent_event_id=start.event_id,
                          retry_attempt=attempt, tool_name=name, arguments=copy.deepcopy(arguments),
                          result=copy.deepcopy(result), status="succeeded" if result["ok"] else "failed",
                          error=None if result["ok"] else ErrorInfo(**result["error"]))
            history.append({"role": "tool", "name": name, "arguments": copy.deepcopy(arguments),
                            "result": copy.deepcopy(result)})
            return copy.deepcopy(result)

    async def execute():
        nonlocal env, final_response
        try:
            permissions = case.permissions.model_copy(deep=True)
            permissions.allowed_tools = [t for t in permissions.allowed_tools if t in case.available_tools]
            env = RetailEnvironment(initial, permissions)
        except Exception as exc:
            raise InfrastructureError("Environment initialization failed") from exc
        adapter.reset(config.seed)
        if hasattr(adapter, "bind_runtime"):
            adapter.bind_runtime(runtime)
        for index, turn in enumerate(case.user_turns):
            if index >= budgets["max_turns"]:
                raise BudgetExceeded("turn_limit")
            recorder.turn_index, recorder.operation_id = index, turn.operation_id
            try:
                text = turn.user_text
                for branch in turn.branches:
                    if matches(env.snapshot(), branch.when):
                        text = branch.user_text
                        break
                definitions = env.definitions()
            except Exception as exc:
                raise InfrastructureError("Scenario context preparation failed") from exc
            recorder.emit("user_message", result={"text": text})
            history.append({"role": "user", "content": text})
            context = AgentContext(text, tuple(copy.deepcopy(history)),
                                   tuple(definitions), index)
            final_response = await adapter.respond(context, call_tool)
            if runtime.failure:
                raise runtime.failure
            if not isinstance(final_response, str):
                raise TypeError("Agent response must be a string")
            recorder.emit("agent_message", result={"text": final_response})
            history.append({"role": "assistant", "content": final_response})

    timeout = asyncio.timeout(config.timeout_seconds)
    try:
        async with timeout:
            await execute()
        if timeout.expired():
            raise TimeoutError
    except TimeoutError:
        if timeout.expired():
            status, failure = "timed_out", "execution_timeout"
        else:
            status, failure = "agent_error", "adapter_failed"
    except BudgetExceeded as exc:
        status, failure = "budget_exhausted", str(exc)
    except RateLimited:
        status, failure = "provider_error", "rate_limited"
    except ProviderError:
        status, failure = "provider_error", "provider_request_failed"
    except InfrastructureError:
        status, failure = "infrastructure_error", "execution_infrastructure_failed"
    except asyncio.CancelledError:
        # Cancellation by batch/worker is not a successful completion.
        if env:
            env.close()
        raise
    except Exception:
        status, failure = "agent_error", "adapter_failed"
    final = initial
    if env is not None:
        try:
            final = env.snapshot()
        except Exception:
            status, failure = "infrastructure_error", "final_snapshot_failed"
        finally:
            env.close()
    recorder.emit("execution_end", status="succeeded" if status == "completed" else "failed",
                  metadata={"execution_status": status, "failure_classification": failure})
    usage = runtime.total_usage()
    cost = None
    if config.pricing and usage and usage.input_tokens is not None and usage.output_tokens is not None:
        cost = (usage.input_tokens * config.pricing.input_per_million
                + usage.output_tokens * config.pricing.output_per_million) / 1_000_000
    return RunRecord(run_id=run_id, case_id=case.case_id, agent_config_id=config.agent_config_id,
                     dataset_version=case.dataset_version, seed=config.seed,
                     initial_state=initial, final_state=final, trace_events=recorder.events,
                     final_agent_response=final_response, execution_status=status,
                     failure_classification=failure, latency_ms=recorder.elapsed(),
                     token_usage=usage, estimated_cost=cost, pricing_metadata=config.pricing,
                     run_config=config.model_copy(deep=True), metadata={"provenance": provenance})


async def run_batch(cases, adapter_factory: Callable[[], AgentAdapter], config, repeats=1,
                    *, on_result=None, stop_event=None):
    """Drain active runs on stop; persist each result before taking the next job.

    on_result may be synchronous or asynchronous. A persistence failure cancels
    sibling workers and propagates to the caller rather than reporting success.
    """
    if repeats < 1:
        raise ValueError("repeats must be positive")
    queue = asyncio.Queue()
    for case in cases:
        for repetition in range(repeats):
            queue.put_nowait((queue.qsize(), case, repetition))
    results = {}

    async def worker():
        while not queue.empty() and not (stop_event and stop_event.is_set()):
            index, case, repetition = queue.get_nowait()
            run_config = config.model_copy(update={"seed": config.seed + repetition})
            run = await run_case(case, adapter_factory(), run_config)
            run.repetition_index = repetition
            if on_result is not None:
                saved = on_result(run)
                if inspect.isawaitable(saved):
                    await saved
            results[index] = run
            queue.task_done()
            # Offline adapters/tools may not await IO; give signals/other workers a turn.
            await asyncio.sleep(0)

    workers = [asyncio.create_task(worker()) for _ in range(min(config.concurrency, queue.qsize()))]
    try:
        await asyncio.gather(*workers)
    finally:
        for task in workers:
            if not task.done():
                task.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
    return [results[index] for index in sorted(results)]
