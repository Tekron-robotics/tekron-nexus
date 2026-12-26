"""NEXUS task worker with text generation and read-only official procurement research."""
import asyncio
import hashlib
import json
import logging
import os
import re
import socket
import time
from pathlib import Path
from typing import Any

import httpx

from app.agents.contracts import AgentResult, TaskAgent
from app.tenants import active_tenant_ids, init_tenant_registry, tenant_db_path
from app.task_engine import (claim_task, complete_task, fail_task, heartbeat, init_task_db, register_task_artifact)

log = logging.getLogger("nexus.worker")


def _config() -> tuple[str, str | None, str, str]:
    # Prefer Gemini when its key is present; all supported providers use the
    # OpenAI-compatible chat-completions interface in execute_task().
    gemini_key = os.getenv("GEMINI_API_KEY")
    free_ai_key = os.getenv("FREE_AI_API_KEY")
    openrouter_key = os.getenv("OPENROUTER_API_KEY")
    if gemini_key:
        base_default, model_default = (
            "https://generativelanguage.googleapis.com/v1beta/openai",
            "gemini-3.8-flash",
        )
    elif free_ai_key and not openrouter_key:
        base_default, model_default = "https://api.free.ai/v1", "auto-coding"
    else:
        base_default, model_default = "https://openrouter.ai/api/v1", "openrouter/free"
    # Explicit NEXUS_LLM_* settings override provider defaults.
    base_url = (os.getenv("NEXUS_LLM_BASE_URL") or base_default).rstrip("/")
    api_key = os.getenv("NEXUS_LLM_API_KEY") or gemini_key or free_ai_key or openrouter_key
    model = os.getenv("NEXUS_LLM_MODEL") or model_default
    db_path = os.getenv("NEXUS_DB", "nexus.db")
    if not model.strip():
        raise RuntimeError("NEXUS_LLM_MODEL cannot be empty.")
    return base_url, api_key, model, db_path


def build_messages(task: dict[str, Any]) -> list[dict[str, str]]:
    payload = task.get("input") or {}
    context = payload.get("context", "")
    constraints = payload.get("constraints", [])
    system = (
        "You are a task-execution agent inside TEKRON NEXUS. Complete the user's stated "
        "text-based task as accurately as possible. Do not claim to have browsed websites, "
        "contacted people, changed accounts, created files, sent messages, made purchases, "
        "or performed any external action. You have no tools. If the task requires external "
        "access, explain exactly what information or authorized integration is missing. "
        "Separate verified facts from assumptions. Return a useful, self-contained deliverable."
    )
    user = {
        "title": task["title"],
        "objective": task["objective"],
        "provided_context": context,
        "constraints": constraints,
    }
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False)}]


async def execute_task(task: dict[str, Any], *, base_url: str, api_key: str,
                       model: str, timeout: float = 90) -> AgentResult:
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body = {
        "model": model,
        "messages": build_messages(task),
        "temperature": 0.2,
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(f"{base_url}/chat/completions", headers=headers, json=body)
        response.raise_for_status()
        data = response.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("Model provider returned no choices.")
    answer = choices[0].get("message", {}).get("content")
    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("Model provider returned an empty text result.")
    return {
        "output": answer.strip(),
        "execution": {
            "provider_endpoint": base_url,
            "model": model,
            "mode": "text_only_no_external_tools",
            "provider_response_id": data.get("id"),
        },
    }


class OpenAICompatibleTextAgent:
    """Concrete provider adapter implementing the shared NEXUS task-agent contract."""

    def __init__(self, *, base_url: str, api_key: str, model: str):
        self.base_url = base_url
        self.api_key = api_key
        self.model = model

    async def execute(self, task: dict[str, Any]) -> AgentResult:
        return await execute_task(
            task, base_url=self.base_url, api_key=self.api_key, model=self.model
        )


async def _execute_with_lease(db_path: str, task_id: str, worker_id: str,
                              executor: TaskAgent, task: dict[str, Any]) -> AgentResult:
    """Keep the task lease alive while a long-running agent is working."""
    try:
        interval = min(max(int(os.getenv("NEXUS_WORKER_HEARTBEAT_SECONDS", "30")), 5), 60)
    except ValueError:
        interval = 30
    pending = asyncio.create_task(executor.execute(task))
    try:
        while True:
            done, _ = await asyncio.wait({pending}, timeout=interval)
            if pending in done:
                result = await pending
                if not heartbeat(db_path, task_id, worker_id, lease_seconds=180):
                    raise RuntimeError("Task lease was lost before agent completion.")
                return result
            if not heartbeat(db_path, task_id, worker_id, lease_seconds=180):
                pending.cancel()
                try:
                    await pending
                except BaseException:
                    pass
                raise RuntimeError("Task lease was lost during agent execution.")
    except BaseException:
        if not pending.done():
            pending.cancel()
        raise


async def run_once(db_path: str, worker_id: str, *, base_url: str, api_key: str | None,
                   model: str, agent: TaskAgent | None = None) -> bool:
    task = claim_task(db_path, worker_id, lease_seconds=180)
    if task is None:
        return False
    task_id = task["id"]
    try:
        # The provider request has a 90-second timeout, shorter than this 180-second lease.
        if not heartbeat(db_path, task_id, worker_id, lease_seconds=180):
            raise RuntimeError("Task lease was lost before provider execution.")
        if agent is not None:
            executor = agent
        else:
            agent_name = str((task.get("input") or {}).get("agent") or "text")
            if agent_name == "procurement_research":
                from app.agents.procurement import ProcurementResearchAgent
                executor = ProcurementResearchAgent()
            elif agent_name == "web_research":
                from app.agents.browser import BrowserResearchAgent
                executor = BrowserResearchAgent()
            elif agent_name == "deep_research":
                if not api_key:
                    raise RuntimeError(
                        "deep_research requires a configured model-provider key (FREE_AI_API_KEY, NEXUS_LLM_API_KEY, or OPENROUTER_API_KEY) for synthesis."
                    )
                from app.agents.deep_research import DeepResearchAgent
                synthesis_agent = OpenAICompatibleTextAgent(
                    base_url=base_url, api_key=api_key, model=model
                )
                reviewer_agent = OpenAICompatibleTextAgent(
                    base_url=base_url, api_key=api_key, model=model
                )
                executor = DeepResearchAgent(
                    synthesis_agent=synthesis_agent,
                    reviewer_agent=reviewer_agent,
                )
            elif agent_name in {"autonomous", "manus_class", "general_agent"}:
                from app.agents.autonomous import AutonomousAgent
                planner = None
                if api_key and os.getenv("NEXUS_AUTONOMOUS_LLM", "0") == "1":
                    async def _llm_planner(obj: str, plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
                        llm = OpenAICompatibleTextAgent(base_url=base_url, api_key=api_key, model=model)
                        probe = {
                            "id": "nexus-planner", "title": "Tool planner", "objective": (
                                "Choose 1-6 tool calls from ONLY [plan, read_file, write_file, "
                                "run_python, web_search, verify] for this objective. Return a JSON "
                                "array of objects {tool, args, why}. Never request external actions."
                            ),
                            "input": {"context": obj, "constraints": ["JSON array only", "No external actions"]},
                        }
                        res = await llm.execute(probe)
                        match = re.search(r"\[.*\]", res["output"], flags=re.DOTALL)
                        return json.loads(match.group(0)) if match else plan
                    planner = _llm_planner
                executor = AutonomousAgent(planner=planner)
            elif agent_name in {"text", "general_text"}:
                if not api_key:
                    raise RuntimeError(
                        "This text task requires a configured model-provider key (FREE_AI_API_KEY, NEXUS_LLM_API_KEY, or OPENROUTER_API_KEY); "
                        "procurement_research and web_research tasks can run without a model key."
                    )
                executor = OpenAICompatibleTextAgent(
                    base_url=base_url, api_key=api_key, model=model
                )
            else:
                raise ValueError(f"Unknown NEXUS agent mode: {agent_name}")
        result = await _execute_with_lease(db_path, task_id, worker_id, executor, task)
        artifact_dir = Path(os.getenv("NEXUS_ARTIFACTS_DIR", "artifacts")).resolve()
        artifact_dir.mkdir(parents=True, exist_ok=True)
        artifact_name = f"{task_id}.md"
        artifact_path = artifact_dir / artifact_name
        temporary_path = artifact_dir / f".{task_id}.tmp"
        output = result.get("output")
        if not isinstance(output, str) or not output.strip():
            raise RuntimeError("Worker output was empty; refusing to create an artifact.")
        temporary_path.write_text(output.rstrip() + "\n", encoding="utf-8")
        temporary_path.replace(artifact_path)
        digest = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
        artifact = register_task_artifact(
            db_path, task_id, name=(task["title"][:240] + ".md"),
            media_type="text/markdown", uri=artifact_name,
            sha256=digest, verified=False,
        )
        result["artifact"] = artifact
        if not complete_task(
            db_path, task_id, worker_id, result,
            evidence="Generated text was saved as a Markdown artifact and its SHA-256 digest computed; "
                     "this verifies artifact persistence only, not factual accuracy or external actions."
        ):
            raise RuntimeError("Task lease was lost before completion could be recorded.")
        return True
    except Exception as exc:
        retryable = not isinstance(exc, ValueError) and "requires a configured model-provider key" not in str(exc)
        fail_task(db_path, task_id, worker_id, f"{type(exc).__name__}: {str(exc)[:1500]}", retryable=retryable)
        log.exception("Task %s failed", task_id)
        return True


def worker_db_paths(owner_db_path: str) -> list[str]:
    """Return the owner workspace and every active tenant workspace."""
    init_tenant_registry(owner_db_path)
    paths = [owner_db_path]
    for tenant_id in active_tenant_ids(owner_db_path):
        path = tenant_db_path(owner_db_path, tenant_id)
        if Path(path).is_file():
            paths.append(path)
    return paths


async def serve() -> None:
    base_url, api_key, model, db_path = _config()
    init_task_db(db_path)
    worker_id = f"{socket.gethostname()}-{os.getpid()}"
    poll_seconds = max(2, int(os.getenv("NEXUS_WORKER_POLL_SECONDS", "10")))
    log.info("NEXUS worker started; model=%s endpoint=%s provider_key_configured=%s", model, base_url, bool(api_key))
    while True:
        worked = False
        for workspace_db in worker_db_paths(db_path):
            if await run_once(
                workspace_db, worker_id, base_url=base_url,
                api_key=api_key, model=model
            ):
                worked = True
        if not worked:
            await asyncio.sleep(poll_seconds)


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    asyncio.run(serve())
