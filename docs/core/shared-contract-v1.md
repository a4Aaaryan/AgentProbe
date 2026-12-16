# Shared contract v1

Status: Stage 0 interface; frozen when the Stage 0 commit is pushed.
Wire version: `schema_version: "1.0"`. Python 3.11+, Pydantic v2.
The authoritative field definitions, defaults, constraints and enum values are
in `agentprobe/contracts.py`; generated JSON Schemas are in `schemas/` alongside
this document. Unknown fields and unknown versions are rejected. Fields with
defaults may be omitted on input; serializers should emit them for portability.

## Boundary and privacy

```python
# Account A, implemented in agentprobe.engine
async def run_case(case: EvaluationCase, adapter: AgentAdapter,
                   config: RunConfig) -> RunRecord: ...
# Account B, implemented independently
def grade_run(case: EvaluationCase, run: RunRecord) -> EvaluationResult: ...
```

B imports only `agentprobe.contracts`; importing it never imports the engine or
environment. A never imports a grader. JSON and JSONL RunRecords are complete
replay inputs. EvaluationCase and RunRecord are evaluator-private artifacts.
The adapter receives current/past observable user messages, permitted tool
definitions and tool results only, never the EvaluationCase object. Expected
outcomes, rules, initial state, branches, metadata and future turns are never
put in agent prompts, results or accessible storage. State can be discovered
only through authorized tools. No hidden chain-of-thought is collected.

## Serialization and paths

Use `model_dump_json()` and `Model.model_validate_json(text)`. UTF-8 JSON; JSONL
is one complete RunRecord per line. Objects have string keys; values are JSON
primitives/arrays/objects. NaN/infinity, Python objects and executable rules are
invalid. Timestamps are ISO 8601 with an explicit timezone (UTC recommended).
IDs are opaque, case-sensitive strings. Turn indexes and sequence numbers are
zero-based. Money in the retail environment is integer minor units (INR paise
in examples); pricing and estimated API cost are non-negative USD amounts.

Restricted JSON paths start at `$`, followed by `.field`, `['literal-key']`,
`["literal-key"]` or `[nonnegative-index]`. No wildcards, recursive descent,
filters, expressions or code evaluation. Example:
`$.orders['order-1'].items[0].quantity`. Missing is distinct from JSON null.
`exists` matches present keys including null; `absent` matches missing only.
`eq/ne` compare JSON values, numeric `lt/le/gt/ge` compare finite numbers excluding
booleans, `contains` checks an array/string/object-key member, and `in` checks
the selected value against the rule's array. Invalid operand types do not match.

## Cases and rules

EvaluationCase records case/dataset IDs, domain, category, difficulty
(`easy/medium/hard`), scenario family and split
(`train/validation/test/development`). It contains 1–20 ordered UserTurns,
canonical initial state, available tools, permissions, expected outcome,
trajectory/state/memory rules, fault schedule, budgets and private metadata.
Permissions contain allowed retailer IDs and tools; allowed tools must be a
subset of available tools. Effective exposure is their intersection.

UserTurn has user_text and an optional evaluator-assigned operation_id. Its
optional branches are ordered predicates on committed state before that turn;
the first matching branch replaces user_text, otherwise use the base text.
Branches never skip backward or execute code. Only the selected text is exposed.
The engine controls operation IDs; agent text cannot assign trace scope.

EventSelector matches event_type, tool_name, status, predicates (AND) on the
whole serialized TraceEvent and optional turn/operation scope. Empty selectors
match any event. A null scope component means unrestricted. Rule scope further
restricts every selector; unrelated operations never satisfy scoped rules.

TrajectoryRule kinds:

| kind | Semantics |
| --- | --- |
| required | At least one matching event; optional count bounds further restrict |
| forbidden | No matching events |
| count | Number of matches is within supplied inclusive bounds |
| dependency | Every `event` has an earlier `related_event` with status succeeded |
| order | Every `event` has an earlier `related_event`; sequence establishes order |
| field_equality | Every event has a match for `field_equality.other` whose other_path equals this_path |

`when` makes a rule conditional on at least one matching trigger in its scope;
without a trigger the rule is inapplicable. Dependencies use successfully
completed events, not mere starts. Counts apply to the declared event type,
so retries can be counted separately from successful completions. Severity is
`info/warning/error/critical`; `critical` is a separate strict-failure flag.

StateRule selects initial/final snapshot or numeric delta (`final - initial`)
at predicate.path. Delta requires numbers in both snapshots. Scoped state rules
use observed mutation boundaries in the scope; no mutations means unchanged
state. MemoryRule specifies introduced scope, applicable scope, human-readable
expected constraint, observable evidence selector and predicate on that evidence.
The grader determines compliance; this package defines data, not grading logic.

FaultKind: `http_500`, `http_429`, `connection_timeout`, `delay`,
`malformed_json`, `unavailable`, `lost_response`. FaultSpec selects a tool,
scope and one-based global tool invocation number (null means any), with
probability [0,1] and delay_ms. Schedules are evaluated in order, first match
per invocation; seeded random selection is reproducible. lost_response is
post-commit; other failures are pre-dispatch, except delay which precedes dispatch.

## Traces and runs

TraceEvent includes IDs, monotonic sequence, turn/operation scope, event type,
timestamp and elapsed_ms, invocation/parent IDs, retry_attempt, tool arguments,
result, status, before/after snapshots, usage, error and metadata.
Optional fields are null when unavailable or inapplicable; metadata defaults to
an empty object. Result may itself be any JSON value, including null.

Event types: `user_message`, `agent_message`, `model_start`, `model_end`,
`tool_start`, `tool_end`, `state_mutation`, `retry`, `fault_injected`,
`execution_end`. Status: `started/succeeded/failed/cancelled` or null.

Within one run sequence numbers strictly increase, IDs are unique, and list
order equals sequence order. Wall-clock timestamps do not determine ordering.
tool_start and tool_end for one attempt share invocation_id; retries get a new
invocation_id with increasing retry_attempt. A completion's parent_event_id
points to its start. Every committed write emits state_mutation after commit
and before tool_end; its independently captured state_before/state_after and
invocation_id are mandatory. Emit mutation even when response is lost. Read
tools and idempotent replays produce no mutation. Cancellation can leave an
unmatched start; preserve it in partial traces. Never fabricate a completion.

RunConfig includes agent_config_id, provider/model, seed, execution budgets,
timeout_seconds, FaultConfig, concurrency, optional pricing, optional spending
limit, explicit allow_paid flag and private configuration metadata. Budgets
bound tools, model calls, tokens and turns. Null token budget is unbounded;
token-budgeted live execution must reserve a finite request allowance.
Case and run budgets both apply, using the tighter value.

RunRecord includes case/run/config/dataset IDs, repetition index, seed,
initial/final snapshots, ordered events, final response, status, failure
classification, latency_ms, usage, estimated_cost, pricing metadata, optional
full RunConfig and execution metadata. Failure classification is a nullable
machine-readable error code; null for success. It may provide more specific
detail than execution_status without creating new status enum values.

| execution_status | Meaning |
| --- | --- |
| completed | Agent execution ended normally; task correctness is not implied |
| timed_out | Wall-clock execution timeout |
| budget_exhausted | Tool/model/turn/token or API spending allowance exhausted |
| agent_error | Adapter/agent failed |
| provider_error | Live model provider failed |
| infrastructure_error | Environment, persistence or execution infrastructure failed |

TokenUsage input_tokens/output_tokens/total_tokens are independently nullable.
Unknown usage is null, never an invented zero; measured zero is valid. Aggregate
usage is unknown for a component if any model call lacks that component.
Estimated cost is null without sufficient usage and pricing. PricingConfig
specifies USD input/output prices per million tokens, source and effective_date.
Costs are estimates, not provider invoices; unknown costs cannot release spend
reservations as zero. Secrets must not be saved in RunConfig/trace metadata.

## Evaluation interface (owned by B)

EvaluationResult dimensions task_completion, trajectory_compliance,
state_consistency, memory_adherence and fault_recovery are bool or null (not
applicable/unassessed). strict_pass is the grader's overall result, null until
evaluated. A true strict_pass cannot coexist with a false dimension or a critical
violation. diagnostic_scores maps named metrics to [0,1] or null. Violations
include rule_id, category (`task/trajectory/state/memory/fault_recovery/execution`),
severity, explanation, offending event IDs, expected and observed JSON values.
Evaluation status: `completed/not_evaluated/error/unsupported`. Non-completed
evaluations require null strict_pass. grader_version is an opaque version ID.
No implementation of these graders is provided by Account A.

## Canonical retail state v1

State is an object with exactly these maps, keyed by entity ID. Arrays of order
items preserve request order; map serialization sorts keys. No wall-clock fields
appear in canonical state. References must exist, quantities are positive
integers, stock is nonnegative, money is nonnegative integer minor units and
discount_bps is 0–10000. Each product has one currency, which must equal the
retailer's currency for an order. IDs generated by writes are `order-000001`,
`ticket-000001`, increasing from existing suffixes in that run.

| map | Entity fields |
| --- | --- |
| retailers | retailer_id, name, currency |
| products | product_id, name, price_minor, currency |
| inventory | retailer_id → product_id → nonnegative stock integer |
| orders | order_id, retailer_id, items, discount_bps, subtotal_minor, total_minor, currency, status, idempotency_key |
| discount_policies | retailer_id, max_discount_bps, min_subtotal_minor |
| escalation_tickets | ticket_id, retailer_id, reason, order_id (nullable), status, idempotency_key |
| retailer_preferences | retailer_id, preferred_product_ids (array), max_order_total_minor (nullable) |
| idempotency | key → {tool_name, arguments, result} |

Order item fields: product_id, quantity, unit_price_minor, line_total_minor.
Order status: `placed/cancelled`; ticket status: `open`. subtotal is sum of line
totals; discount is floor(subtotal * discount_bps / 10000); total is subtotal
minus discount. place_order atomically validates retailer, product, currency,
discount policy threshold and inventory, decrements stock and inserts order.
Preferences are observable agent constraints, not automatic write restrictions.
cancel_order restores stock exactly once; repeat cancellation returns the order
without additional changes. Orders cannot be deleted or edited.

## Tool interfaces

All arguments are JSON objects; reject unknown keys, wrong types and bool-as-int.
Every tool requires retailer_id and authorization for that retailer. An empty
permission list grants no access. Responses are `{ "ok": true, "data": ... }`
or `{ "ok": false, "error": { "code": ..., "message": ...,
"retryable": false, "details": {} } }`. Tools never reveal evaluator fields or
raw database handles. Only allowed tool definitions are exposed to agents.

| tool | Arguments in addition to retailer_id | Successful data |
| --- | --- | --- |
| get_inventory | product_id: string or null (default null) | {inventory: {product_id: quantity}} |
| get_product_price | product_id: string | {product_id, price_minor, currency} |
| get_customer_preferences | none | preference entity |
| get_discount_policy | none | policy entity |
| place_order | items: nonempty array of {product_id, quantity}; discount_bps: integer default 0; idempotency_key: nonempty string | order entity |
| cancel_order | order_id: string; idempotency_key: nonempty string | order entity |
| create_escalation | reason: nonempty string; order_id: string or null default null; idempotency_key: nonempty string | ticket entity |
| get_order_history | none | {orders: [order entities sorted by order_id]} |

Duplicate product IDs within an order are rejected. Unknown entities return
NOT_FOUND; cross-retailer orders return PERMISSION_DENIED without revealing
their data. Other errors: INVALID_ARGUMENT, INSUFFICIENT_INVENTORY,
DISCOUNT_NOT_ALLOWED, CURRENCY_MISMATCH, IDEMPOTENCY_CONFLICT, TOOL_NOT_ALLOWED,
INTERNAL_ERROR. Domain errors are not retryable. Injected failures use fault
kind upper-case error codes, with retryable true except MALFORMED_JSON.

Write keys are global within each run. After permission and argument validation,
an identical tool+canonical-arguments replay returns the original stored result
with no further mutation, even if response delivery previously failed. Reusing a
key with different arguments/tool gives IDEMPOTENCY_CONFLICT. Failed transactions
do not reserve keys. Key record and business mutation commit atomically. The
idempotency map is evaluator-visible state, never a read tool. Database access
is internal only. Each run gets a fresh SQLite connection/database; no agent
receives a database path or connection. Docker is an execution/deployment aid,
not a hardened sandbox for untrusted code.

## Complete examples and machine schemas

`examples/case.json`, `examples/run.json` and `examples/evaluation.json` are
complete validated objects. The example asks for inventory and records a
read-only successful run; the illustrative evaluation result is contract data,
not an implemented grader. `examples/state.json` supplies every canonical map.
`schemas/*.json` describes all public fields, enum values, defaults and nullability.
Tests validate all examples and JSON round trips.
