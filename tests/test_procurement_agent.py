import asyncio

import pytest

from app.agents.procurement import ProcurementResearchAgent


def test_procurement_agent_builds_source_linked_report(monkeypatch):
    async def ted(query, limit):
        assert query == "autonomous inspection robotics"
        assert limit == 12
        return [{
            "title": "Autonomous inspection services",
            "buyer": "Example public utility",
            "source": "TED",
            "source_url": "https://ted.europa.eu/notice/example",
            "region": "EU",
            "estimated_value": 125000,
            "currency": "EUR",
            "deadline": "2027-02-01",
            "description": "Inspection robotics procurement.",
            "verification": "unverified",
        }]

    async def sam(query, limit):
        raise RuntimeError("SAM_API_KEY is not configured")

    monkeypatch.setattr("app.agents.procurement.search_ted", ted)
    monkeypatch.setattr("app.agents.procurement.search_sam", sam)
    result = asyncio.run(ProcurementResearchAgent().execute({
        "title": "Research inspection buyers",
        "objective": "Find public procurement notices",
        "input": {
            "query": "autonomous inspection robotics",
            "limit": 12,
        },
    }))
    assert result["execution"]["mode"] == "procurement_research"
    assert result["execution"]["source_counts"]["TED"] == 1
    assert result["execution"]["source_status"]["SAM.gov"]["status"] == "unavailable"
    assert "Autonomous inspection services" in result["output"]
    assert "https://ted.europa.eu/notice/example" in result["output"]
    assert "unverified leads" in result["output"]


def test_procurement_agent_requires_at_least_one_available_source(monkeypatch):
    async def unavailable(*args, **kwargs):
        raise RuntimeError("offline")

    monkeypatch.setattr("app.agents.procurement.search_ted", unavailable)
    monkeypatch.setattr("app.agents.procurement.search_sam", unavailable)
    with pytest.raises(RuntimeError, match="All procurement sources were unavailable"):
        asyncio.run(ProcurementResearchAgent().execute({
            "title": "Research",
            "objective": "robotics",
            "input": {},
        }))
