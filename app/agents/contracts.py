"""Typed contract shared by NEXUS task agents."""
from typing import Any, Protocol, TypedDict


class AgentResult(TypedDict):
    output: str
    execution: dict[str, Any]


class TaskAgent(Protocol):
    async def execute(self, task: dict[str, Any]) -> AgentResult:
        """Execute a text task and return a structured result."""
        ...
