"""API-only models; frozen evaluator contracts remain unchanged."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agentprobe.contracts import EvaluationCase, RunConfig, RunRecord

BatchId = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BatchSubmission(APIModel):
    batch_id: BatchId  # Required so a caller can safely retry an ambiguous HTTP outcome.
    cases: list[EvaluationCase] = Field(min_length=1, max_length=50)
    config: RunConfig = Field(default_factory=lambda: RunConfig(agent_config_id="reference-v1"))
    repetitions: int = Field(default=1, ge=1, le=20, strict=True)

    @model_validator(mode="after")
    def offline_bounds(self):
        if len(self.cases) * self.repetitions > 200 or len({case.case_id for case in self.cases}) != len(self.cases):
            raise ValueError("unique cases and at most 200 logical tasks are required")
        if self.config.provider != "offline" or self.config.allow_paid or self.config.api_spending_limit is not None:
            raise ValueError("provider-backed distributed execution is disabled")
        return self


class AcceptedBatch(APIModel):
    batch_id: str
    total_logical_tasks: int
    publication_pending: bool
    published_messages: int | None


class BatchProgress(APIModel):
    batch_id: str
    state: Literal["pending", "running", "completed", "completed_with_exhausted_tasks"]
    total_logical_tasks: int
    pending: int
    running: int
    completed: int
    exhausted: int
    execution_attempts: int
    infrastructure_failures: int
    committed_results: int
    batch_complete: bool

    @classmethod
    def from_store(cls, value):
        states, finished = value["states"], value["finished"]
        state = ("completed_with_exhausted_tasks" if states.get("exhausted", 0) else "completed") if finished else (
            "running" if states.get("running", 0) else "pending")
        return cls(batch_id=value["batch_id"], state=state, total_logical_tasks=value["total_tasks"],
                   **{name: states.get(name, 0) for name in ("pending", "running", "completed", "exhausted")},
                   execution_attempts=value["execution_attempts"], infrastructure_failures=value["infrastructure_failed_attempts"],
                   committed_results=value["committed_results"], batch_complete=finished)


class ResultPage(APIModel):
    batch_id: str
    items: list[RunRecord]
    next_cursor: str | None
    batch_complete: bool


class Health(APIModel):
    ready: bool
    application: Literal["ready"] = "ready"
    postgres: bool
    redis: bool


class APIError(APIModel):
    code: str
    message: str
