"""Frozen v1 wire models. No engine, environment, or grading dependencies."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

SCHEMA_VERSION = "1.0"
NonNegative = Annotated[int, Field(ge=0)]
Positive = Annotated[int, Field(gt=0)]
JsonObject = dict[str, JsonValue]


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True, allow_inf_nan=False)


class Versioned(WireModel):
    schema_version: Literal["1.0"] = SCHEMA_VERSION


class EventType(str, Enum):
    USER_MESSAGE = "user_message"
    AGENT_MESSAGE = "agent_message"
    MODEL_START = "model_start"
    MODEL_END = "model_end"
    TOOL_START = "tool_start"
    TOOL_END = "tool_end"
    STATE_MUTATION = "state_mutation"
    RETRY = "retry"
    FAULT_INJECTED = "fault_injected"
    EXECUTION_END = "execution_end"


class EventStatus(str, Enum):
    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ExecutionStatus(str, Enum):
    COMPLETED = "completed"
    TIMED_OUT = "timed_out"
    BUDGET_EXHAUSTED = "budget_exhausted"
    AGENT_ERROR = "agent_error"
    PROVIDER_ERROR = "provider_error"
    INFRASTRUCTURE_ERROR = "infrastructure_error"


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class Comparison(str, Enum):
    EQ = "eq"
    NE = "ne"
    LT = "lt"
    LE = "le"
    GT = "gt"
    GE = "ge"
    EXISTS = "exists"
    ABSENT = "absent"
    CONTAINS = "contains"
    IN = "in"


class Predicate(WireModel):
    path: str = Field(pattern=r"^\$(?:\.[A-Za-z_][A-Za-z0-9_]*|\[['\"][^'\"]+['\"]\]|\[\d+\])*$")
    operator: Comparison
    value: JsonValue = None


class Scope(WireModel):
    turn_index: NonNegative | None = None
    operation_id: str | None = None


class EventSelector(WireModel):
    event_type: EventType | None = None
    tool_name: str | None = None
    status: EventStatus | None = None
    predicates: list[Predicate] = Field(default_factory=list)
    scope: Scope = Field(default_factory=Scope)


class FieldEquality(WireModel):
    other: EventSelector
    this_path: str
    other_path: str


class TrajectoryRule(WireModel):
    rule_id: str
    kind: Literal["required", "forbidden", "dependency", "order", "count", "field_equality"]
    event: EventSelector
    related_event: EventSelector | None = None
    field_equality: FieldEquality | None = None
    min_count: NonNegative | None = None
    max_count: NonNegative | None = None
    when: EventSelector | None = None
    scope: Scope = Field(default_factory=Scope)
    severity: Severity = Severity.ERROR
    critical: bool = False

    @model_validator(mode="after")
    def coherent(self):
        if self.kind in {"dependency", "order"} and self.related_event is None:
            raise ValueError("dependency/order requires related_event")
        if self.kind == "field_equality" and self.field_equality is None:
            raise ValueError("field_equality requires field paths and other selector")
        if self.kind == "count" and self.min_count is None and self.max_count is None:
            raise ValueError("count requires at least one bound")
        if self.min_count is not None and self.max_count is not None:
            if self.min_count > self.max_count:
                raise ValueError("min_count exceeds max_count")
        return self


class StateRule(WireModel):
    rule_id: str
    source: Literal["initial", "final", "delta"] = "final"
    predicate: Predicate
    scope: Scope = Field(default_factory=Scope)
    severity: Severity = Severity.ERROR
    critical: bool = False


class MemoryRule(WireModel):
    rule_id: str
    introduced: Scope
    applies_to: Scope
    expected_constraint: str
    evidence: EventSelector
    predicate: Predicate
    severity: Severity = Severity.ERROR
    critical: bool = False


class TurnBranch(WireModel):
    """Evaluator-private condition on committed state before the turn."""

    when: Predicate
    user_text: str


class UserTurn(WireModel):
    user_text: str
    operation_id: str | None = None
    branches: list[TurnBranch] = Field(default_factory=list)


class ExecutionBudgets(WireModel):
    max_tool_calls: Positive = 100
    max_model_calls: Positive = 50
    max_tokens: Positive | None = None
    max_turns: Annotated[int, Field(ge=1, le=20)] = 20


class FaultKind(str, Enum):
    HTTP_500 = "http_500"
    HTTP_429 = "http_429"
    CONNECTION_TIMEOUT = "connection_timeout"
    DELAY = "delay"
    MALFORMED_JSON = "malformed_json"
    UNAVAILABLE = "unavailable"
    LOST_RESPONSE = "lost_response"


class FaultSpec(WireModel):
    fault_id: str
    kind: FaultKind
    tool_name: str | None = None
    invocation_number: Positive | None = None
    scope: Scope = Field(default_factory=Scope)
    delay_ms: NonNegative = 0
    probability: Annotated[float, Field(ge=0, le=1)] = 1.0


class FaultConfig(WireModel):
    schedule: list[FaultSpec] = Field(default_factory=list)
    random_seed: int | None = None


class Permissions(WireModel):
    retailer_ids: list[str] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)


class EvaluationCase(Versioned):
    case_id: str = Field(min_length=1)
    dataset_version: str
    domain: str = "retail"
    category: str
    difficulty: Literal["easy", "medium", "hard"] = "easy"
    scenario_family: str
    split: Literal["train", "validation", "test", "development"] = "test"
    user_turns: list[UserTurn] = Field(min_length=1, max_length=20)
    initial_state: JsonObject
    available_tools: list[str]
    permissions: Permissions
    expected_outcome: JsonObject = Field(default_factory=dict)
    trajectory_rules: list[TrajectoryRule] = Field(default_factory=list)
    state_invariants: list[StateRule] = Field(default_factory=list)
    memory_rules: list[MemoryRule] = Field(default_factory=list)
    fault_schedule: list[FaultSpec] = Field(default_factory=list)
    budgets: ExecutionBudgets = Field(default_factory=ExecutionBudgets)
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def permitted_tools(self):
        if not set(self.permissions.allowed_tools) <= set(self.available_tools):
            raise ValueError("permissions must be a subset of available_tools")
        return self


class TokenUsage(WireModel):
    input_tokens: NonNegative | None = None
    output_tokens: NonNegative | None = None
    total_tokens: NonNegative | None = None


class ErrorInfo(WireModel):
    code: str
    message: str
    retryable: bool = False
    details: JsonObject = Field(default_factory=dict)


class TraceEvent(Versioned):
    run_id: str
    case_id: str
    event_id: str
    sequence_number: NonNegative
    turn_index: NonNegative | None = None
    operation_id: str | None = None
    event_type: EventType
    timestamp: datetime
    elapsed_ms: Annotated[float, Field(ge=0)]
    invocation_id: str | None = None
    parent_event_id: str | None = None
    retry_attempt: NonNegative = 0
    tool_name: str | None = None
    arguments: JsonObject | None = None
    result: JsonValue = None
    status: EventStatus | None = None
    state_before: JsonObject | None = None
    state_after: JsonObject | None = None
    token_usage: TokenUsage | None = None
    error: ErrorInfo | None = None
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def event_requirements(self):
        if self.timestamp.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        if self.event_type in {EventType.TOOL_START, EventType.TOOL_END}:
            if not self.invocation_id or not self.tool_name:
                raise ValueError("tool events require invocation_id and tool_name")
        if self.event_type == EventType.STATE_MUTATION:
            if self.state_before is None or self.state_after is None or not self.invocation_id:
                raise ValueError("mutation requires observed snapshots and invocation_id")
        return self


class PricingConfig(WireModel):
    currency: Literal["USD"] = "USD"
    input_per_million: Annotated[float, Field(ge=0)]
    output_per_million: Annotated[float, Field(ge=0)]
    source: str
    effective_date: str


class RunConfig(Versioned):
    agent_config_id: str
    provider: str = "offline"
    model: str = "reference"
    seed: int = 0
    budgets: ExecutionBudgets = Field(default_factory=ExecutionBudgets)
    timeout_seconds: Annotated[float, Field(gt=0)] = 60.0
    faults: FaultConfig = Field(default_factory=FaultConfig)
    concurrency: Positive = 1
    pricing: PricingConfig | None = None
    api_spending_limit: Annotated[float, Field(gt=0)] | None = None
    allow_paid: bool = False
    metadata: JsonObject = Field(default_factory=dict)


class RunRecord(Versioned):
    run_id: str
    case_id: str
    agent_config_id: str
    dataset_version: str
    repetition_index: NonNegative = 0
    seed: int
    initial_state: JsonObject
    final_state: JsonObject
    trace_events: list[TraceEvent]
    final_agent_response: str | None = None
    execution_status: ExecutionStatus
    failure_classification: str | None = None
    latency_ms: Annotated[float, Field(ge=0)]
    token_usage: TokenUsage | None = None
    estimated_cost: Annotated[float, Field(ge=0)] | None = None
    pricing_metadata: PricingConfig | None = None
    run_config: RunConfig | None = None
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def ordered_events(self):
        ids = set()
        last = -1
        for event in self.trace_events:
            if event.run_id != self.run_id or event.case_id != self.case_id:
                raise ValueError("trace event belongs to another run/case")
            if event.sequence_number <= last or event.event_id in ids:
                raise ValueError("events must have increasing sequences and unique IDs")
            last = event.sequence_number
            ids.add(event.event_id)
        return self


class Violation(WireModel):
    rule_id: str
    category: Literal["task", "trajectory", "state", "memory", "fault_recovery", "execution"]
    severity: Severity
    explanation: str
    offending_event_ids: list[str] = Field(default_factory=list)
    expected_behaviour: JsonValue = None
    observed_behaviour: JsonValue = None


class EvaluationResult(Versioned):
    run_id: str
    case_id: str
    task_completion: bool | None = None
    trajectory_compliance: bool | None = None
    state_consistency: bool | None = None
    memory_adherence: bool | None = None
    fault_recovery: bool | None = None
    strict_pass: bool | None = None
    critical_violation: bool = False
    diagnostic_scores: dict[str, Annotated[float, Field(ge=0, le=1)] | None] = Field(default_factory=dict)
    violations: list[Violation] = Field(default_factory=list)
    grader_version: str
    evaluation_status: Literal["completed", "not_evaluated", "error", "unsupported"]

    @model_validator(mode="after")
    def strict_status(self):
        if self.evaluation_status != "completed" and self.strict_pass is not None:
            raise ValueError("unevaluated result must have null strict_pass")
        if self.strict_pass is True:
            axes = [self.task_completion, self.trajectory_compliance, self.state_consistency,
                    self.memory_adherence, self.fault_recovery]
            if self.critical_violation or any(axis is False for axis in axes):
                raise ValueError("strict_pass conflicts with failed dimension/critical violation")
        return self
