import pytest

from app.worker import build_messages, execute_task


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


@pytest.mark.asyncio
async def test_execute_task_uses_openai_compatible_chat_completions(monkeypatch):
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
    result = await execute_task(
        sample_task(), base_url="https://provider.example/v1",
        api_key="test-key", model="test-model"
    )
    assert result["output"] == "A concise research brief."
    assert result["execution"]["mode"] == "text_only_no_external_tools"


@pytest.mark.asyncio
async def test_execute_task_rejects_empty_provider_result(monkeypatch):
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
        await execute_task(sample_task(), base_url="https://provider.example/v1",
                           api_key="test-key", model="test-model")
