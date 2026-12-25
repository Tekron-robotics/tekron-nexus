"""Read-only public-web research using an isolated Playwright browser."""
import asyncio
import ipaddress
import socket
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from playwright.async_api import async_playwright

from app.agents.contracts import AgentResult


def _url_parts(url: str) -> tuple[str, int]:
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid URL or port.") from exc
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Only HTTP and HTTPS pages can be opened.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are not allowed.")
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or host in {"localhost"} or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local and internal hosts are not allowed.")
    port = port or (443 if parsed.scheme.lower() == "https" else 80)
    if port not in {80, 443}:
        raise ValueError("Only standard HTTP and HTTPS ports are allowed.")
    return host, port


async def _assert_public_url(url: str) -> None:
    """Reject local/private destinations before every browser request."""
    host, port = _url_parts(url)
    try:
        loop = asyncio.get_running_loop()
        records = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("The requested host could not be resolved.") from exc
    addresses = {record[4][0].split("%", 1)[0] for record in records}
    if not addresses:
        raise ValueError("The requested host has no address.")
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise ValueError("The requested host resolved to an invalid address.") from exc
        if not ip.is_global:
            raise ValueError("Private, loopback, link-local, and reserved IP addresses are blocked.")


def _display_url(url: str) -> str:
    """Remove common secret-bearing query parameters from report links."""
    parsed = urlsplit(url)
    sensitive = {"key", "api_key", "token", "access_token", "password", "secret", "auth"}
    query = [
        (key, "[redacted]" if key.lower() in sensitive else value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
    ]
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ""))


def _unwrap_search_result(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.hostname and parsed.hostname.endswith("duckduckgo.com"):
        values = dict(parse_qsl(parsed.query))
        if values.get("uddg"):
            return values["uddg"]
    return url


class BrowserResearchAgent:
    """Search and read public pages; never submits forms or performs write actions."""

    async def execute(self, task: dict[str, Any]) -> AgentResult:
        payload = task.get("input") or {}
        query = str(
            payload.get("query") or payload.get("context") or task.get("objective") or ""
        ).strip()
        raw_urls = payload.get("urls") or []
        if not isinstance(raw_urls, list):
            raise ValueError("The URLs input must be a list.")
        urls = [str(item).strip() for item in raw_urls if str(item).strip()][:5]
        if not urls and len(query) < 2:
            raise ValueError("Web research needs a query of at least 2 characters or a list of URLs.")

        try:
            max_pages = int(payload.get("max_pages", 5))
            timeout_ms = int(payload.get("timeout_ms", 15000))
        except (TypeError, ValueError):
            max_pages, timeout_ms = 5, 15000
        max_pages = min(max(max_pages, 1), 5)
        timeout_ms = min(max(timeout_ms, 5000), 30000)

        pages: list[dict[str, str]] = []
        failures: list[str] = []
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            try:
                context = await browser.new_context(
                    java_script_enabled=False,
                    accept_downloads=False,
                    service_workers="block",
                )

                async def guard_request(route):
                    request = route.request
                    try:
                        if request.method not in {"GET", "HEAD"}:
                            await route.abort("blockedbyclient")
                            return
                        await _assert_public_url(request.url)
                        await route.continue_()
                    except Exception:
                        await route.abort("blockedbyclient")

                await context.route("**/*", guard_request)
                page = await context.new_page()
                page.set_default_timeout(timeout_ms)

                if not urls:
                    search_url = "https://html.duckduckgo.com/html/?" + urlencode({"q": query})
                    await _assert_public_url(search_url)
                    await page.goto(search_url, wait_until="domcontentloaded", timeout=timeout_ms)
                    found = await page.locator("a.result__a").evaluate_all(
                        "(nodes) => nodes.slice(0, 5).map(a => ({title: (a.innerText || a.textContent || '').trim(), url: a.href}))"
                    )
                    for item in found:
                        target = _unwrap_search_result(str(item.get("url") or ""))
                        if target and target not in urls:
                            urls.append(target)
                    urls = urls[:max_pages]

                for target in urls[:max_pages]:
                    try:
                        await _assert_public_url(target)
                        response = await page.goto(
                            target, wait_until="domcontentloaded", timeout=timeout_ms
                        )
                        if response is not None and response.status >= 400:
                            failures.append(f"{_display_url(target)} — HTTP {response.status}")
                            continue
                        title = (await page.title()).strip() or "Untitled page"
                        body = await page.locator("body").inner_text(timeout=timeout_ms)
                        pages.append({
                            "title": title[:300],
                            "url": _display_url(page.url or target),
                            "text": body[:5000].strip(),
                        })
                    except Exception as exc:
                        failures.append(f"{_display_url(target)} — {type(exc).__name__}")
                await context.close()
            finally:
                await browser.close()

        if not pages and failures:
            raise RuntimeError("No public pages could be read. " + "; ".join(failures[:5]))

        lines = [
            "# TEKRON NEXUS — Web Research",
            "",
            f"**Query:** {query or 'User-supplied URLs'}",
            f"**Pages read:** {len(pages)}",
            "",
            "> Read-only research. Pages are not independently fact-checked. The browser blocks non-GET/HEAD requests, embedded credentials, non-standard ports, and private/internal network destinations.",
        ]
        for index, item in enumerate(pages, start=1):
            lines.extend([
                "",
                f"## {index}. {item['title']}",
                f"Source: {item['url']}",
                "",
                item["text"] or "No readable page text was returned.",
            ])
        if failures:
            lines.extend(["", "## Pages not read"])
            lines.extend(f"- {item}" for item in failures[:10])

        return {
            "output": "\n".join(lines).strip() + "\n",
            "execution": {
                "mode": "read_only_browser_research",
                "query": query,
                "pages_read": len(pages),
                "pages_failed": len(failures),
                "max_pages": max_pages,
                "javascript_enabled": False,
                "allowed_methods": ["GET", "HEAD"],
                "external_actions": False,
            },
        }
