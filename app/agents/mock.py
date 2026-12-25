"""Deterministic mock agent for offline tests and contract checks."""
from typing import Any

from app.agents.contracts import AgentResult


class DeterministicMockAgent:
    async def execute(self, task: dict[str, Any]) -> AgentResult:
        title = str(task.get("title") or "Untitled task").strip()
        objective = str(task.get("objective") or "").strip()
        return {
            "output": (
                f"# {title}\\n\\nObjective:\\n\\n{objective}\\n\\n"
                "This is deterministic mock output. No websites, accounts, or external systems were accessed."
            ),
            "execution": {
                "mode": "deterministic_mock",
                "external_actions": False,
            },
        }
