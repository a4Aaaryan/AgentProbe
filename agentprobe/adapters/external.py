"""Integrate an external agent without granting direct environment access."""

from collections.abc import Awaitable, Callable

from .base import AgentAdapter, AgentContext, ToolCaller


class ExternalAdapter(AgentAdapter):
    def __init__(self, respond: Callable[[AgentContext, ToolCaller], Awaitable[str]],
                 reset: Callable[[int], None] | None = None):
        self._respond = respond
        self._reset = reset

    def reset(self, seed):
        if self._reset:
            self._reset(seed)

    async def respond(self, context, call_tool):
        return await self._respond(context, call_tool)
