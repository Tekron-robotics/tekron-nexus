"""Read-only procurement research agent using official TED and SAM.gov APIs."""
import asyncio
from typing import Any

from app.agents.contracts import AgentResult
from app.sources import search_sam, search_ted


class ProcurementResearchAgent:
    """Search public procurement notices and produce a source-linked Markdown brief."""

    async def execute(self, task: dict[str, Any]) -> AgentResult:
        payload = task.get("input") or {}
        query = str(
            payload.get("query") or payload.get("context") or task.get("objective") or ""
        ).strip()
        if len(query) < 2:
            raise ValueError("Procurement research needs a search query of at least 2 characters.")
        try:
            limit = int(payload.get("limit", 25))
        except (TypeError, ValueError):
            limit = 25
        limit = min(max(limit, 1), 100)

        names = ["TED", "SAM.gov"]
        results = await asyncio.gather(
            search_ted(query, limit),
            search_sam(query, limit),
            return_exceptions=True,
        )
        source_status: dict[str, dict[str, Any]] = {}
        records_by_source: dict[str, list[dict[str, Any]]] = {}
        for name, result in zip(names, results):
            if isinstance(result, Exception):
                message = (
                    "SAM_API_KEY is not configured."
                    if isinstance(result, RuntimeError) and "SAM_API_KEY is not configured" in str(result)
                    else "Source request failed; inspect server logs for details."
                )
                source_status[name] = {
                    "status": "unavailable",
                    "error": f"{type(result).__name__}: {message}",
                    "returned": 0,
                }
                records_by_source[name] = []
            else:
                source_status[name] = {"status": "ok", "returned": len(result)}
                records_by_source[name] = result

        if all(item["status"] == "unavailable" for item in source_status.values()):
            reasons = "; ".join(
                f"{name}: {status['error']}" for name, status in source_status.items()
            )
            raise RuntimeError(f"All procurement sources were unavailable. {reasons}")

        lines = [
            "# TEKRON NEXUS — Procurement Research",
            "",
            f"**Search:** {query}",
            f"**Records returned:** {sum(len(items) for items in records_by_source.values())}",
            "",
            "> Source records are unverified leads. Open each official notice and confirm eligibility, dates, values, and requirements before acting.",
        ]
        for name in names:
            status = source_status[name]
            lines.extend(["", f"## {name}"])
            if status["status"] == "unavailable":
                lines.append(f"Source unavailable: {status['error']}")
                continue
            records = records_by_source[name]
            if not records:
                lines.append("No matching notices were returned.")
                continue
            for index, record in enumerate(records, start=1):
                title = str(record.get("title") or "Untitled notice").strip()
                buyer = record.get("buyer") or "Not stated"
                deadline = record.get("deadline") or "Not stated"
                region = record.get("region") or "Not stated"
                value = record.get("estimated_value")
                currency = record.get("currency") or ""
                value_text = (
                    f"{currency} {value:,.2f}".strip()
                    if isinstance(value, (int, float))
                    else "Not stated"
                )
                lines.extend([
                    "",
                    f"### {index}. {title}",
                    f"- Buyer: {buyer}",
                    f"- Region: {region}",
                    f"- Estimated value: {value_text}",
                    f"- Deadline: {deadline}",
                ])
                description = str(record.get("description") or "").strip()
                if description:
                    lines.append(f"- Description: {description[:1200]}")
                url = record.get("source_url")
                if url:
                    lines.append(f"- Official notice: {url}")
                lines.append(f"- Verification: {record.get('verification') or 'unverified'}")

        output = "\n".join(lines).strip() + "\n"
        return {
            "output": output,
            "execution": {
                "mode": "procurement_research",
                "query": query,
                "source_status": source_status,
                "source_counts": {
                    name: len(records_by_source[name]) for name in names
                },
                "verification": "unverified_leads",
                "external_actions": False,
            },
        }
