import asyncio
from types import SimpleNamespace

import pytest

import app.agents.browser as browser_module
from app.agents.browser import BrowserResearchAgent, _assert_public_url, _display_url, _url_parts


def test_browser_rejects_non_http_and_nonstandard_ports():
    with pytest.raises(ValueError, match="Only HTTP and HTTPS"):
        _url_parts("file:///etc/passwd")
    with pytest.raises(ValueError, match="standard HTTP"):
        _url_parts("https://example.com:8443/report")


def test_browser_rejects_loopback_addresses():
    with pytest.raises(ValueError, match="Private"):
        asyncio.run(_assert_public_url("http://127.0.0.1"))


def test_browser_redacts_secret_query_parameters():
    url = _display_url("https://example.com/report?api_key=SECRET&view=full")
    assert "SECRET" not in url
    assert "api_key=%5Bredacted%5D" in url
    assert "view=full" in url


def test_browser_agent_reads_public_page_without_enabling_write_actions(monkeypatch):
    class FakeLocator:
        async def inner_text(self, timeout=None):
            return "Public research page body with useful facts."

        async def evaluate_all(self, script):
            return []

    class FakePage:
        url = "https://example.com/research"

        def set_default_timeout(self, timeout):
            self.timeout = timeout

        async def goto(self, url, **kwargs):
            self.url = url
            return None

        async def title(self):
            return "Example Research"

        def locator(self, selector):
            return FakeLocator()

    class FakeRoute:
        def __init__(self):
            self.request = SimpleNamespace(method="POST", url="https://example.com/submit")
            self.aborted = False
            self.continued = False

        async def abort(self, code=None):
            self.aborted = True

        async def continue_(self):
            self.continued = True

    class FakeContext:
        def __init__(self):
            self.page = FakePage()
            self.post_route = FakeRoute()
            self.post_was_blocked = False

        async def route(self, pattern, handler):
            await handler(self.post_route)
            self.post_was_blocked = self.post_route.aborted and not self.post_route.continued

        async def new_page(self):
            return self.page

        async def close(self):
            pass

    class FakeBrowser:
        def __init__(self):
            self.context = FakeContext()

        async def new_context(self, **kwargs):
            assert kwargs["java_script_enabled"] is False
            assert kwargs["accept_downloads"] is False
            return self.context

        async def close(self):
            pass

    class FakeChromium:
        def __init__(self):
            self.browser = FakeBrowser()

        async def launch(self, headless=True):
            assert headless is True
            return self.browser

    class FakePlaywrightContext:
        def __init__(self):
            self.playwright = SimpleNamespace(chromium=FakeChromium())

        async def __aenter__(self):
            return self.playwright

        async def __aexit__(self, *args):
            pass

    fake_runtime = FakePlaywrightContext()
    async def allow_test_host(url):
        return None

    monkeypatch.setattr(browser_module, "async_playwright", lambda: fake_runtime)
    monkeypatch.setattr(browser_module, "_assert_public_url", allow_test_host)
    result = asyncio.run(BrowserResearchAgent().execute({
        "title": "Read a public page",
        "objective": "Summarize the supplied page",
        "input": {"urls": ["https://example.com/research"]},
    }))

    assert result["execution"]["mode"] == "read_only_browser_research"
    assert result["execution"]["pages_read"] == 1
    assert "Example Research" in result["output"]
    assert "Public research page body" in result["output"]
    assert "read-only" in result["output"].lower()
    assert fake_runtime.playwright.chromium.browser.context.post_was_blocked is True
