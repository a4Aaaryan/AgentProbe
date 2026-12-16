# Retail execution

RetailEnvironment creates a private SQLite database (in memory by default).
Canonical entity maps are stored as one JSON document in a transactional state
table: this keeps fixture snapshots lossless and all cross-entity writes atomic.
BEGIN IMMEDIATE serializes writers; no agents receive connections or SQL access.
This simulator favors correctness and reproducibility over large-catalog query
performance. On-disk paths must be fresh; existing state tables are rejected.

Each tool validates strict arguments and permission before access. Writes check
stock and discount policy, atomically persist business state and idempotency
records, commit, then notify the trace observer before delivering the result.
The engine owns the environment and observer. A callback failure propagates as
infrastructure failure; the committed state is still available for the final run.

Adapters implement reset(seed) and async respond(context, call_tool). Context
contains only current text, past observable history, permitted tool definitions
and turn index. ExternalAdapter wraps an async function. ScriptedAgent is a
controlled fixture. DefectiveAgent intentionally duplicates writes. ReferenceAgent
accepts explicit JSON tool commands and simple inventory requests; it is not a
general natural-language planner. Scripts must be separate agent configuration,
never generated from private expected outcomes.

Host-process Python adapters are trusted code. Tool access boundaries protect
normal adapter interfaces, not malicious Python introspection. An OS-level
security boundary is outside the standalone simulator's guarantees.
