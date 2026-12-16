"""Adapters receive observables only. Trusted adapters run in the host process."""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

ToolCaller = Callable[[str, dict], Awaitable[dict]]


@dataclass(frozen=True)
class AgentContext:
    user_text: str
    history: tuple[dict, ...]
    tools: tuple[dict, ...]
    turn_index: int


class AgentAdapter(ABC):
    def reset(self, seed: int):
        """Reset mutable state between independent runs. A batch uses fresh instances."""

    @abstractmethod
    async def respond(self, context: AgentContext, call_tool: ToolCaller) -> str:
        """Process one revealed user turn. Never request an EvaluationCase."""
