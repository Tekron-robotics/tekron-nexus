import asyncio
from pathlib import Path
import pytest

from app.worker import build_messages, execute_task, run_once


def sample_task():
    return {
        "title": "Draft a market research brief",
        "objective": "Compare the supplied competitors and identify gaps.",
        "input": {"context": "Competitor A: low-cost; Competitor B: premium.",
                  "constraints": ["Do not invent market share."]},
    }


def test_build_messages_includes_task_and_external_action_limits():
    messages = build_messages(sample_task())
    assert "Compare the supplied competitors" in messages[1]["content"]
    assert "no tools" in messages[0]["content"]
    assert "Do not claim to have browsed" in messages[0]["content"]


def test_execute_task_uses_openai_compatible_chat_completions(monkeypatch):
    import app.worker as worker

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"id": "resp-test", "choices": [
                {"message": {"content": "A concise research brief."}}
            ]}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, headers, json):
            assert url == "https://provider.example/v1/chat/completions"
            assert headers["Authorization"] == "Bearer test-key"
            assert json["model"] == "test-model"
            return FakeResponse()

    monkeypatch.setattr(worker.httpx, "AsyncClient", FakeClient)
    result = asyncio.run(execute_task(
        sample_task(), base_url="https://provider.example/v1",
        api_key="test-key", model="test-model"
    ))
    assert result["output"] == "A concise research brief."
    assert result["execution"]["mode"] == "text_only_no_external_tools"


def test_execute_task_rejects_empty_provider_result(monkeypatch):
    import app.worker as worker

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": " "}}]}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(worker.httpx, "AsyncClient", FakeClient)
    with pytest.raises(RuntimeError, match="empty text result"):
        asyncio.run(execute_task(sample_task(), base_url="https://provider.example/v1",
                                 api_key="test-key", model="test-model"))

def test_run_once_claims_and_completes_approved_task(tmp_path, monkeypatch):
    import app.worker as worker
    from app.task_engine import create_task, get_task, init_task_db, task_artifacts

    monkeypatch.setenv("NEXUS_ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    db_path = str(tmp_path / "worker.db")
    init_task_db(db_path)
    task = create_task(db_path, title="Summarize supplied notes",
                       objective="Produce a concise summary")
    async def fake_execute(*args, **kwargs):
        return {"output": "Summary generated.", "execution": {"mode": "test"}}
    monkeypatch.setattr(worker, "execute_task", fake_execute)

    worked = asyncio.run(worker.run_once(
        db_path, "test-worker", base_url="https://provider.example/v1",
        api_key="test-key", model="test-model"
    ))
    saved = get_task(db_path, task["id"])
    assert worked is True
    assert saved["status"] == "completed"
    assert saved["result"]["output"] == "Summary generated."
    artifact = saved["result"]["artifact"]
    assert artifact["verified"] is False
    assert artifact["sha256"]
    artifact_path = Path(tmp_path / "artifacts" / artifact["uri"])
    assert artifact_path.read_text(encoding="utf-8") == "Summary generated.\n"
    assert task_artifacts(db_path, task["id"])[0]["sha256"] == artifact["sha256"]


def test_run_once_does_not_execute_after_lease_is_lost(tmp_path, monkeypatch):
    import app.worker as worker
    from app.task_engine import create_task, get_task, init_task_db

    db_path = str(tmp_path / "lease-lost.db")
    init_task_db(db_path)
    task = create_task(db_path, title="Lease test", objective="Do not run without a lease")

    async def should_not_execute(*args, **kwargs):
        raise AssertionError("provider must not be called after lease loss")

    monkeypatch.setattr(worker, "heartbeat", lambda *args, **kwargs: False)
    monkeypatch.setattr(worker, "execute_task", should_not_execute)
    worked = asyncio.run(worker.run_once(
        db_path, "test-worker", base_url="https://provider.example/v1",
        api_key="test-key", model="test-model"
    ))
    saved = get_task(db_path, task["id"])
    assert worked is True
    assert saved["status"] == "queued"
    assert "lease was lost" in saved["error"]


def test_deterministic_mock_agent_implements_typed_contract():
    from app.agents.contracts import TaskAgent
    from app.agents.mock import DeterministicMockAgent

    agent: TaskAgent = DeterministicMockAgent()
    result = asyncio.run(agent.execute(sample_task()))
    assert result["execution"]["mode"] == "deterministic_mock"
    assert "Compare the supplied competitors" in result["output"]
    assert "No websites" in result["output"]


def test_run_once_accepts_injected_mock_agent(tmp_path, monkeypatch):
    from app.agents.mock import DeterministicMockAgent
    from app.task_engine import create_task, get_task, init_task_db

    monkeypatch.setenv("NEXUS_ARTIFACTS_DIR", str(tmp_path / "mock-artifacts"))
    db_path = str(tmp_path / "mock-worker.db")
    init_task_db(db_path)
    task = create_task(db_path, title="Offline mock run",
                       objective="Exercise the typed agent adapter without network access")
    worked = asyncio.run(run_once(
        db_path, "mock-worker", base_url="https://unused.invalid",
        api_key="unused", model="unused", agent=DeterministicMockAgent()
    ))
    saved = get_task(db_path, task["id"])
    assert worked is True
    assert saved["status"] == "completed"
    assert saved["result"]["execution"]["mode"] == "deterministic_mock"
    assert saved["result"]["artifact"]["verified"] is False


def test_worker_routes_procurement_research_without_model_key(tmp_path, monkeypatch):
    import app.agents.procurement as procurement
    from app.task_engine import create_task, get_task, init_task_db

    async def ted(query, limit):
        return [{
            "title": "Robotics inspection notice",
            "buyer": "Utility buyer",
            "source": "TED",
            "source_url": "https://ted.europa.eu/notice/worker-test",
            "region": "EU",
            "estimated_value": None,
            "currency": "EUR",
            "deadline": None,
            "description": "Read-only test record",
            "verification": "unverified",
        }]

    async def sam(query, limit):
        raise RuntimeError("SAM_API_KEY is not configured")

    monkeypatch.setattr(procurement, "search_ted", ted)
    monkeypatch.setattr(procurement, "search_sam", sam)
    monkeypatch.setenv("NEXUS_ARTIFACTS_DIR", str(tmp_path / "procurement-artifacts"))
    db_path = str(tmp_path / "procurement-worker.db")
    init_task_db(db_path)
    task = create_task(
        db_path, title="Research robotics notices",
        objective="Find live robotics procurement notices",
        payload={"agent": "procurement_research", "query": "robotics"},
    )
    worked = asyncio.run(run_once(
        db_path, "procurement-worker", base_url="https://unused.invalid",
        api_key=None, model="unused",
    ))
    saved = get_task(db_path, task["id"])
    assert worked is True
    assert saved["status"] == "completed"
    assert saved["result"]["execution"]["mode"] == "procurement_research"
    assert "worker-test" in saved["result"]["output"]


def test_worker_config_allows_procurement_only_mode_without_model_key(monkeypatch):
    import app.worker as worker

    monkeypatch.delenv("NEXUS_LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    config = worker._config()
    assert config[1] is None

def test_worker_config_selects_free_ai_when_its_key_is_configured(monkeypatch):
    import app.worker as worker

    monkeypatch.delenv("NEXUS_LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("FREE_AI_API_KEY", "free-ai-test-key")
    monkeypatch.delenv("NEXUS_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("NEXUS_LLM_MODEL", raising=False)
    base_url, api_key, model, _ = worker._config()
    assert base_url == "https://api.free.ai/v1"
    assert api_key == "free-ai-test-key"
    assert model == "auto-coding"

def test_worker_config_uses_free_ai_defaults_when_env_file_values_are_blank(monkeypatch):
    import app.worker as worker

    monkeypatch.setenv("FREE_AI_API_KEY", "free-ai-test-key")
    monkeypatch.setenv("NEXUS_LLM_BASE_URL", "")
    monkeypatch.setenv("NEXUS_LLM_MODEL", "")
    monkeypatch.setenv("NEXUS_LLM_API_KEY", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    base_url, api_key, model, _ = worker._config()
    assert base_url == "https://api.free.ai/v1"
    assert api_key == "free-ai-test-key"
    assert model == "auto-coding"


def test_worker_explicit_provider_settings_override_free_ai_defaults(monkeypatch):
    import app.worker as worker

    monkeypatch.setenv("FREE_AI_API_KEY", "free-ai-test-key")
    monkeypatch.setenv("NEXUS_LLM_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("NEXUS_LLM_MODEL", "custom-model")
    base_url, api_key, model, _ = worker._config()
    assert base_url == "https://provider.example/v1"
    assert api_key == "free-ai-test-key"
    assert model == "custom-model"


def test_worker_routes_web_research_without_model_key(tmp_path, monkeypatch):
    import app.agents.browser as browser_agent
    from app.task_engine import create_task, get_task, init_task_db

    class FakeBrowserResearchAgent:
        async def execute(self, task):
            return {
                "output": "# Public web research\\nSource: https://example.com",
                "execution": {"mode": "read_only_browser_research", "pages_read": 1},
            }

    monkeypatch.setattr(browser_agent, "BrowserResearchAgent", FakeBrowserResearchAgent)
    monkeypatch.setenv("NEXUS_ARTIFACTS_DIR", str(tmp_path / "web-artifacts"))
    db_path = str(tmp_path / "web-worker.db")
    init_task_db(db_path)
    task = create_task(
        db_path, title="Research public sources",
        objective="Find public information about robotics",
        payload={"agent": "web_research", "query": "robotics"},
    )
    worked = asyncio.run(run_once(
        db_path, "web-worker", base_url="https://unused.invalid",
        api_key=None, model="unused",
    ))
    saved = get_task(db_path, task["id"])
    assert worked is True
    assert saved["status"] == "completed"
    assert saved["result"]["execution"]["mode"] == "read_only_browser_research"


def test_worker_routes_browser_research_without_model_key(tmp_path, monkeypatch):
    import app.agents.browser as browser_agent
    from app.task_engine import create_task, get_task, init_task_db

    class FakeBrowserResearchAgent:
        async def execute(self, task):
            return {
                "output": "# Browser research\\nRead-only page excerpt.",
                "execution": {"mode": "read_only_browser_research", "pages_read": 1},
            }

    monkeypatch.setattr(browser_agent, "BrowserResearchAgent", FakeBrowserResearchAgent)
    monkeypatch.setenv("NEXUS_ARTIFACTS_DIR", str(tmp_path / "browser-artifacts"))
    db_path = str(tmp_path / "browser-worker.db")
    init_task_db(db_path)
    task = create_task(
        db_path, title="Read public web pages",
        objective="Research public robotics information",
        payload={"agent": "web_research", "query": "robotics"},
    )
    worked = asyncio.run(run_once(
        db_path, "browser-worker", base_url="https://unused.invalid",
        api_key=None, model="unused",
    ))
    saved = get_task(db_path, task["id"])
    assert worked is True
    assert saved["status"] == "completed"
    assert saved["result"]["execution"]["mode"] == "read_only_browser_research"


def test_worker_routes_deep_research_to_two_agent_pipeline(tmp_path, monkeypatch):
    import app.worker as worker
    import app.agents.deep_research as deep_research
    from app.task_engine import create_task, get_task, init_task_db

    class FakeBrowserAgent:
        async def execute(self, task):
            return {
                "output": "Source: https://example.org/report\\nEvidence text.",
                "execution": {"pages_read": 1},
            }

    class FakeTextAgent:
        def __init__(self, **kwargs):
            pass

        async def execute(self, task):
            return {
                "output": "Synthesized findings from supplied evidence.",
                "execution": {"mode": "fake"},
            }

    monkeypatch.setattr(deep_research, "BrowserResearchAgent", FakeBrowserAgent)
    monkeypatch.setattr(worker, "OpenAICompatibleTextAgent", FakeTextAgent)
    monkeypatch.setenv("NEXUS_ARTIFACTS_DIR", str(tmp_path / "deep-artifacts"))
    db_path = str(tmp_path / "deep-worker.db")
    init_task_db(db_path)
    task = create_task(
        db_path, title="Deep research task",
        objective="Research a public program",
        payload={"agent": "deep_research", "query": "public program"},
    )
    worked = asyncio.run(run_once(
        db_path, "deep-worker", base_url="https://unused.invalid",
        api_key="test-key", model="unused",
    ))
    saved = get_task(db_path, task["id"])
    assert worked is True
    assert saved["status"] == "completed"
    assert saved["result"]["execution"]["mode"] == "deep_research"
    assert "Synthesized findings" in saved["result"]["output"]


def test_worker_scans_owner_and_active_tenant_databases(tmp_path, monkeypatch):
    from app.main import init_db
    from app.tenants import create_tenant, revoke_tenant, tenant_db_path
    from app.worker import worker_db_paths

    owner_db = str(tmp_path / "owner.db")
    init_db(owner_db)
    active = create_tenant(owner_db, "Active workspace")
    inactive = create_tenant(owner_db, "Revoked workspace")
    active_path = tenant_db_path(owner_db, active["id"])
    inactive_path = tenant_db_path(owner_db, inactive["id"])
    init_db(active_path)
    init_db(inactive_path)
    assert revoke_tenant(owner_db, inactive["id"])

    monkeypatch.setenv("NEXUS_TENANT_DB_DIR", str(tmp_path / "tenants"))
    paths = worker_db_paths(owner_db)
    assert owner_db in paths
    assert active_path in paths
    assert inactive_path not in paths



def test_worker_config_selects_gemini_free_api_when_key_is_configured(monkeypatch):
    import app.worker as worker

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-key")
    monkeypatch.delenv("NEXUS_LLM_API_KEY", raising=False)
    monkeypatch.delenv("FREE_AI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("NEXUS_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("NEXUS_LLM_MODEL", raising=False)

    base_url, api_key, model, _ = worker._config()
    assert base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert api_key == "gemini-test-key"
    assert model == "gemini-3.8-flash"


def test_worker_explicit_settings_override_gemini_defaults(monkeypatch):
    import app.worker as worker

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-key")
    monkeypatch.setenv("NEXUS_LLM_BASE_URL", "https://custom.example/v1")
    monkeypatch.setenv("NEXUS_LLM_MODEL", "custom-model")
    base_url, api_key, model, _ = worker._config()
    assert base_url == "https://custom.example/v1"
    assert api_key == "gemini-test-key"
    assert model == "custom-model"


def test_execute_task_gemini_uses_openai_compatible_endpoint(monkeypatch):
    import app.worker as worker

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"id": "gemini-test-response", "choices": [
                {"message": {"content": "NEXUS_GEMINI_OK"}}
            ]}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, headers, json):
            assert url == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
            assert headers["Authorization"] == "Bearer gemini-test-key"
            assert json["model"] == "gemini-3.8-flash"
            return FakeResponse()

    monkeypatch.setattr(worker.httpx, "AsyncClient", FakeClient)
    result = asyncio.run(worker.execute_task(
        sample_task(),
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        api_key="gemini-test-key",
        model="gemini-3.8-flash",
    ))
    assert result["output"] == "NEXUS_GEMINI_OK"
    assert result["execution"]["provider_response_id"] == "gemini-test-response"
