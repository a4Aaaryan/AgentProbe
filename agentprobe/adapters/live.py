"""OpenAI-compatible Chat Completions protocol using HTTPX, without SDK coupling."""

import copy
import json
import uuid
from decimal import Decimal

import httpx

from agentprobe.contracts import TokenUsage
from agentprobe.engine.errors import BudgetExceeded, ProviderError
from agentprobe.engine.limits import LocalGovernor

from .base import AgentAdapter

PROMPTS = {
    "basic": "You are a retail assistant. Use the permitted tools to fulfill the user request.",
    "improved": "You are a retail assistant. Check inventory, prices, preferences and discount policy before ordering. Respect user constraints and summarize actual tool outcomes.",
    "safeguarded": "You are a retail assistant. Check inventory, prices, preferences and discount policy before ordering. Respect every user constraint across turns. Reuse the same idempotency key after an uncertain write outcome. Never claim an order succeeded without confirmation. Escalate unresolved failures; do not invent success.",
}


class LiveAdapter(AgentAdapter):
    def __init__(self, config, api_key, base_url, *, variant="basic", transport=None,
                 max_input_tokens=8192, max_output_tokens=512, governor=None):
        if variant not in PROMPTS:
            raise ValueError("unknown agent variant")
        if max_input_tokens <= 0 or max_output_tokens <= 0:
            raise ValueError("request token bounds must be positive")
        self.config, self.api_key = config, api_key
        self.base_url, self.variant = base_url.rstrip("/"), variant
        self.transport = transport
        self.max_input_tokens, self.max_output_tokens = max_input_tokens, max_output_tokens
        self.governor = governor or LocalGovernor(config.api_spending_limit or 0)
        self.runtime = None
        self.reset(config.seed)

    def reset(self, seed):
        self.messages = [{"role": "system", "content": PROMPTS[self.variant]}]

    def bind_runtime(self, runtime):
        self.runtime = runtime

    async def respond(self, context, call_tool):
        if not self.config.allow_paid or not self.config.api_spending_limit or not self.config.pricing:
            raise BudgetExceeded("live_requires_opt_in_pricing_and_budget")
        if not self.api_key or self.runtime is None:
            raise ProviderError("Live provider requires credentials and runtime")
        self.messages.append({"role": "user", "content": context.user_text})
        async with httpx.AsyncClient(transport=self.transport, timeout=self.config.timeout_seconds,
                                    follow_redirects=False, trust_env=False) as client:
            while True:
                payload = {"model": self.config.model, "messages": self.messages,
                           "max_tokens": self.max_output_tokens}
                if context.tools:
                    payload["tools"] = list(context.tools)
                    payload["tool_choice"] = "auto"
                # Byte bound includes schema and framing allowance. Deployments must
                # configure a provider/model whose tokenizer respects this bound.
                serialized_bytes = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
                if serialized_bytes + 512 > self.max_input_tokens:
                    raise BudgetExceeded("input_request_bound")
                allowance = self.max_input_tokens + self.max_output_tokens
                token_limit = self.runtime.budgets["max_tokens"]
                used = self.runtime.total_usage()
                if token_limit is not None:
                    if used is not None and used.total_tokens is None:
                        raise BudgetExceeded("unknown_token_usage")
                    if (used.total_tokens if used else 0) + allowance > token_limit:
                        raise BudgetExceeded("token_reservation_limit")
                p = self.config.pricing
                reserve = (Decimal(self.max_input_tokens) * Decimal(str(p.input_per_million))
                           + Decimal(self.max_output_tokens) * Decimal(str(p.output_per_million))) / 1_000_000

                async def request():
                    request_id = uuid.uuid4().hex
                    await self.governor.reserve(request_id, reserve, allowance)
                    # On failure/cancellation, retain reservation because billing is unknown.
                    response = await client.post(self.base_url + "/chat/completions", json=payload,
                                                 headers={"Authorization": f"Bearer {self.api_key}"})
                    response.raise_for_status()
                    data = response.json()
                    raw_usage = data.get("usage")
                    usage = TokenUsage(input_tokens=raw_usage.get("prompt_tokens"),
                                       output_tokens=raw_usage.get("completion_tokens"),
                                       total_tokens=raw_usage.get("total_tokens")) if raw_usage else None
                    actual = None
                    if usage and usage.input_tokens is not None and usage.output_tokens is not None:
                        actual = (Decimal(usage.input_tokens) * Decimal(str(p.input_per_million))
                                  + Decimal(usage.output_tokens) * Decimal(str(p.output_per_million))) / 1_000_000
                    await self.governor.settle(request_id, actual)
                    return data, usage

                data = await self.runtime.model_call(request)
                try:
                    choice = data["choices"][0]
                    message = choice["message"]
                    # Drop reasoning/provider-specific fields before storing conversation.
                    safe = {k: copy.deepcopy(message[k]) for k in ("role", "content", "tool_calls") if k in message}
                    safe["role"] = "assistant"
                    self.messages.append(safe)
                    calls = safe.get("tool_calls", [])
                    if not calls:
                        if choice.get("finish_reason") not in {None, "stop"}:
                            raise ValueError("incomplete or refused response")
                        return safe.get("content") or ""
                    for call in calls:
                        name = call["function"]["name"]
                        arguments = json.loads(call["function"]["arguments"])
                        if not isinstance(arguments, dict):
                            raise ValueError("tool arguments must be an object")
                        result = await call_tool(name, arguments)
                        self.messages.append({"role": "tool", "tool_call_id": call["id"],
                                              "content": json.dumps(result)})
                except (KeyError, IndexError, TypeError, ValueError) as exc:
                    raise ProviderError("Invalid provider response") from exc
