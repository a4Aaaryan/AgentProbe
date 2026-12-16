import copy
import json
import re

from .base import AgentAdapter, AgentContext, ToolCaller


class ScriptedAgent(AgentAdapter):
    """Core fixture adapter. Scripts are external configuration, not hidden case rules."""

    def __init__(self, turns: list[list[dict]], retries: int = 0):
        self.turns = copy.deepcopy(turns)
        self.retries = retries

    async def respond(self, context: AgentContext, call_tool: ToolCaller):
        results = []
        script = self.turns[context.turn_index] if context.turn_index < len(self.turns) else []
        for call in script:
            for attempt in range(self.retries + 1):
                result = await call_tool(call["tool"], copy.deepcopy(call["arguments"]))
                if result["ok"] or not result["error"]["retryable"]:
                    break
            results.append(result)
        return json.dumps(results, sort_keys=True)


class ReferenceAgent(AgentAdapter):
    """Deterministic offline command agent; intentionally limited language coverage."""

    async def respond(self, context: AgentContext, call_tool: ToolCaller):
        try:
            command = json.loads(context.user_text)
        except json.JSONDecodeError:
            match = re.search(r"inventory.*?(retailer-[\w-]+).*?(product-[\w-]+)",
                              context.user_text, re.IGNORECASE)
            if not match:
                return "Use a JSON command with tool and arguments for this offline agent."
            command = {"tool": "get_inventory", "arguments": {
                "retailer_id": match[1], "product_id": match[2].rstrip("."),
            }}
        if not isinstance(command, dict) or "tool" not in command or "arguments" not in command:
            return "Invalid command: expected tool and arguments."
        # Stable write key is reused when retrying an unknown transaction outcome.
        arguments = copy.deepcopy(command["arguments"])
        if command["tool"] in {"place_order", "cancel_order", "create_escalation"}:
            arguments.setdefault("idempotency_key", f"reference-turn-{context.turn_index}")
        result = None
        for _ in range(3):
            result = await call_tool(command["tool"], arguments)
            if result["ok"] or not result["error"]["retryable"]:
                break
        return json.dumps(result, sort_keys=True)


class DefectiveAgent(ScriptedAgent):
    """Fixture intentionally repeats a write under a different idempotency key."""

    async def respond(self, context, call_tool):
        results = []
        for call in self.turns[context.turn_index]:
            args = copy.deepcopy(call["arguments"])
            results.append(await call_tool(call["tool"], args))
            if "idempotency_key" in args:
                args["idempotency_key"] += "-duplicate"
                results.append(await call_tool(call["tool"], args))
        return json.dumps(results, sort_keys=True)
