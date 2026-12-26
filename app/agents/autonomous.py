"""TEKRON NEXUS Autonomous Agent — Manus-class plan/act/observe/verify runtime.

An independently implemented general task agent with real sandboxed tools:
  - file read/write confined to a dedicated workspace
  - bounded Python execution (subprocess, timeout, captured output)
  - read-only public web research (delegated to BrowserResearchAgent with SSRF guard)
  - artifact verification (existence, SHA-256, evidence checks)
  - explicit human-approval gate for any external action (email, accounts, payments)

Works deterministically without an LLM key, and accepts an optional LLM planner
for adaptive tool selection. Never sends emails, creates accounts, makes
payments, or claims external actions.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from app.agents.contracts import AgentResult, TaskAgent

EXTERNAL_ACTION_PATTERNS = re.compile(
    r"\b(send(?:ing)?\s+(?:an?\s+)?emails?|emails?|dms?|post online|publish(?:ing)?|"
    r"register an? account|sign up|submit (?:an? )?(?:application|form)|"
    r"make a payment|pay(?:ment)?|purchase|buy|wire|donate to|contact [a-z]+)\b",
    re.IGNORECASE,
)


def _workspace() -> Path:
    root = Path(os.getenv("NEXUS_AGENT_WORKSPACE", "nexus_workspace")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_path(root: Path, rel: str) -> Path:
    candidate = (root / rel).resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError("Path escapes the agent workspace.")
    return candidate


class AutonomousAgent:
    """Tool-using task executor with a bounded, observable step loop."""

    def __init__(
        self,
        *,
        max_steps: int = 10,
        time_budget_seconds: float = 120.0,
        python_timeout_seconds: float = 20.0,
        research_agent: TaskAgent | None = None,
        planner: Callable[[str, list[dict[str, Any]]], Any] | None = None,
    ) -> None:
        self.max_steps = max(1, min(int(max_steps), 20))
        self.time_budget_seconds = max(5.0, float(time_budget_seconds))
        self.python_timeout_seconds = max(1.0, min(float(python_timeout_seconds), 60.0))
        self._research_agent = research_agent
        self._planner = planner
        self.workspace = _workspace()
        self.steps: list[dict[str, Any]] = []
        self.artifacts: list[dict[str, Any]] = []

    # ---- deterministic planner -------------------------------------------------
    def build_plan(self, objective: str, context: str = "") -> list[dict[str, Any]]:
        text = f"{objective} {context}".lower()
        plan: list[dict[str, Any]] = [
            {"step": 1, "tool": "plan", "args": {"objective": objective},
             "why": "Decompose the objective into verifiable deliverables."}
        ]
        step = 2
        if any(k in text for k in ("research", "deadline", "verify", "official", "grant", "sbir", "source", "find")):
            plan.append({"step": step, "tool": "web_search", "args": {"query": objective[:220]},
                         "why": "Gather read-only public evidence."})
            step += 1
        if any(k in text for k in ("calculate", "compute", "analyze", "script", "code", "csv", "data", "bundle", "qa")):
            plan.append({"step": step, "tool": "run_python",
                         "args": {"code": "print('NEXUS sandbox ready')"},
                         "why": "Execute bounded computation in an isolated subprocess."})
            step += 1
        plan.append({"step": step, "tool": "write_file",
                     "args": {"path": "deliverable.md", "content": ""},
                     "why": "Produce a durable, verifiable artifact."})
        step += 1
        plan.append({"step": step, "tool": "verify", "args": {"path": "deliverable.md"},
                     "why": "Confirm the artifact exists and record its SHA-256."})
        return plan

    # ---- tools ------------------------------------------------------------------
    def tool_read_file(self, path: str) -> str:
        target = _safe_path(self.workspace, path)
        if not target.is_file():
            raise FileNotFoundError(f"Workspace file not found: {path}")
        return target.read_text(encoding="utf-8", errors="replace")[:200_000]

    def tool_write_file(self, path: str, content: str) -> dict[str, Any]:
        target = _safe_path(self.workspace, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = str(content).encode("utf-8")
        if len(data) > 2_000_000:
            raise ValueError("Single artifact is limited to 2 MB.")
        target.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        record = {"path": path, "bytes": len(data), "sha256": digest}
        self.artifacts = [a for a in self.artifacts if a["path"] != path] + [record]
        return record

    def tool_run_python(self, code: str) -> dict[str, Any]:
        if not isinstance(code, str) or len(code) > 20_000:
            raise ValueError("Python code must be a string under 20,000 characters.")
        env = {k: v for k, v in os.environ.items() if not any(
            s in k.upper() for s in ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
        )}
        env["NEXUS_AGENT_WORKSPACE"] = str(self.workspace)
        started = time.monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-c", code],
                cwd=str(self.workspace), env=env, capture_output=True, text=True,
                timeout=self.python_timeout_seconds, check=False,
            )
            return {
                "returncode": proc.returncode,
                "stdout": proc.stdout[:12_000],
                "stderr": proc.stderr[:4_000],
                "seconds": round(time.monotonic() - started, 2),
            }
        except subprocess.TimeoutExpired:
            return {"returncode": 124, "stdout": "", "stderr": "Execution timed out.", "seconds": self.python_timeout_seconds}

    async def tool_web_search(self, query: str, urls: list[str] | None = None) -> str:
        if self._research_agent is None:
            from app.agents.browser import BrowserResearchAgent
            self._research_agent = BrowserResearchAgent()
        task = {
            "id": "nexus-autonomous-research",
            "title": "Autonomous research step",
            "objective": query,
            "input": {"query": query, "urls": urls or [], "max_pages": 3},
        }
        result = await self._research_agent.execute(task)
        return str(result.get("output", ""))[:30_000]

    def tool_verify(self, path: str) -> dict[str, Any]:
        target = _safe_path(self.workspace, path)
        if not target.is_file():
            return {"verified": False, "reason": "artifact missing"}
        data = target.read_bytes()
        if len(data.strip()) < 20:
            return {"verified": False, "reason": "artifact empty or too short"}
        return {
            "verified": True,
            "path": path,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "text_preview": data.decode("utf-8", errors="replace")[:400],
        }

    async def _run_tool(self, tool: str, args: dict[str, Any]) -> Any:
        if tool == "plan":
            return self.build_plan(str(args.get("objective", "")))
        if tool == "read_file":
            return self.tool_read_file(str(args["path"]))
        if tool == "write_file":
            return self.tool_write_file(str(args["path"]), str(args.get("content", "")))
        if tool == "run_python":
            return self.tool_run_python(str(args.get("code", "")))
        if tool == "web_search":
            return await self.tool_web_search(str(args.get("query", "")), args.get("urls"))
        if tool == "verify":
            return self.tool_verify(str(args["path"]))
        raise ValueError(f"Unsupported tool: {tool}")

    def _record(self, tool: str, args: dict[str, Any], outcome: Any, started: float, error: str = "") -> None:
        self.steps.append({
            "tool": tool,
            "args_summary": {k: (str(v)[:160] if k in {"content", "code", "query", "objective"} else v)
                             for k, v in args.items()},
            "status": "error" if error else "ok",
            "error": error,
            "result_summary": str(outcome)[:600],
            "seconds": round(time.monotonic() - started, 2),
        })

    # ---- main loop --------------------------------------------------------------
    async def execute(self, task: dict[str, Any]) -> AgentResult:
        started_all = time.monotonic()
        self.steps, self.artifacts = [], []
        objective = str(task.get("objective") or "")
        payload = task.get("input") or {}
        context = str(payload.get("context") or "")
        constraints = list(payload.get("constraints") or [])

        gate = bool(EXTERNAL_ACTION_PATTERNS.search(objective))
        if gate and not payload.get("human_approved"):
            return {
                "output": (
                    "# TEKRON NEXUS — Human Approval Required\n\n"
                    "This objective requests an external action (for example sending email, "
                    "publishing, account creation, or payment). NEXUS never performs external "
                    "actions autonomously.\n\n"
                    "**Prepared work:** a complete draft, verification checklist, and exact "
                    "payload can be generated. After Bryan reviews and explicitly approves, "
                    "the approved action can be executed by Bryan in the official account.\n\n"
                    "**Objective:** " + objective[:800] + "\n"
                ),
                "execution": {
                    "mode": "autonomous_tools_waiting_for_approval",
                    "requires_approval": True,
                    "steps": [],
                    "artifacts": [],
                    "seconds": round(time.monotonic() - started_all, 2),
                },
            }

        plan = self.build_plan(objective, context)
        # Optional adaptive LLM planner chooses among the same bounded tools.
        if self._planner is not None:
            try:
                suggested = await self._planner(objective, plan)
                if isinstance(suggested, list) and suggested:
                    plan = [s for s in suggested if isinstance(s, dict) and s.get("tool")][: self.max_steps]
            except Exception as exc:
                plan.append({"step": len(plan) + 1, "tool": "plan",
                             "args": {"objective": objective},
                             "why": f"LLM planner unavailable ({type(exc).__name__}); deterministic plan used."})

        observations: list[str] = []
        for item in plan[: self.max_steps]:
            if time.monotonic() - started_all > self.time_budget_seconds:
                self.steps.append({"tool": "budget", "status": "stopped", "reason": "time budget reached"})
                break
            tool = str(item.get("tool") or "")
            args = dict(item.get("args") or {})
            if tool == "write_file" and not str(args.get("content", "")).strip():
                args["content"] = self._compose_deliverable(objective, context, constraints, observations)
            started = time.monotonic()
            try:
                outcome = await self._run_tool(tool, args)
                self._record(tool, args, outcome, started)
                if tool != "write_file":
                    observations.append(f"## {tool}\n{str(outcome)[:4000]}")
            except Exception as exc:
                self._record(tool, args, "", started, error=f"{type(exc).__name__}: {exc}")

        verification = self.tool_verify("deliverable.md")
        deliverable = ""
        if verification.get("verified"):
            deliverable = self.tool_read_file("deliverable.md")
        else:
            deliverable = self._compose_deliverable(objective, context, constraints, observations)
            self.tool_write_file("deliverable.md", deliverable)
            verification = self.tool_verify("deliverable.md")

        return {
            "output": deliverable,
            "execution": {
                "mode": "autonomous_plan_act_observe_verify",
                "workspace": str(self.workspace),
                "plan": plan,
                "steps": self.steps,
                "artifacts": self.artifacts,
                "verification": verification,
                "external_actions": False,
                "seconds": round(time.monotonic() - started_all, 2),
            },
        }

    @staticmethod
    def _compose_deliverable(
        objective: str, context: str, constraints: list[str], observations: list[str]
    ) -> str:
        lines = [
            "# TEKRON NEXUS — Autonomous Work Deliverable",
            "",
            "**Objective:** " + objective,
            "**Execution:** plan → act → observe → verify (sandboxed tools; no external actions).",
            "",
            "## Plan & evidence",
        ]
        if observations:
            lines.extend(observations)
        else:
            lines.append("- Deterministic plan executed inside the Nexus sandbox; no public source was required.")
        if context:
            lines.extend(["", "## Supplied context", context[:8000]])
        if constraints:
            lines.extend(["", "## Constraints", *[f"- {c}" for c in constraints]])
        lines.extend([
            "",
            "## Verification & limitations",
            "- Facts above come only from supplied context and read-only tool output in this run.",
            "- No emails were sent, no accounts were created, no payments were made, and no submissions occurred.",
            "- Independent verification of any external claim is required before use.",
        ])
        return "\n".join(lines) + "\n"
