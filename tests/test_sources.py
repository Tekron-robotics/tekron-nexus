from app.sources import normalize_sam, normalize_ted


def test_ted_normalization_preserves_source_and_unverified_status():
    item = normalize_ted({
        "publication-number": "123456-2026",
        "title": {"eng": "Autonomous infrastructure inspection"},
        "buyer-name": "Example Authority",
        "estimated-value": {"amount": "1250000", "currency": "EUR"},
        "deadline-date": "2027-02-01",
    })
    assert item["source"] == "TED"
    assert item["title"] == "Autonomous infrastructure inspection"
    assert item["estimated_value"] == 1250000
    assert item["currency"] == "EUR"
    assert item["verification"] == "unverified"
    assert "123456-2026" in item["source_url"]


def test_sam_normalization_uses_official_notice_reference():
    item = normalize_sam({
        "title": "Robotics maintenance services",
        "noticeId": "abc123",
        "fullParentPathName": "Example Department",
        "responseDeadLine": "2027-01-15",
    })
    assert item["source"] == "SAM.gov"
    assert item["buyer"] == "Example Department"
    assert item["source_url"] == "https://sam.gov/opp/abc123/view"
    assert item["verification"] == "unverified"


def test_combined_discovery_imports_available_sources(client, monkeypatch):
    async def ted(query, limit):
        return [{
            "title": "EU robotics inspection contract",
            "buyer": "EU Utility",
            "source": "TED",
            "source_url": "https://ted.example/notice/1",
            "region": "EU",
            "category": "Public procurement",
            "estimated_value": None,
            "currency": "EUR",
            "deadline": None,
            "description": "Robotics inspection",
            "verification": "unverified",
        }]

    async def sam(query, limit):
        raise RuntimeError("SAM_API_KEY is not configured")

    monkeypatch.setattr(main, "search_ted", ted)
    monkeypatch.setattr(main, "search_sam", sam)
    response = client.post("/api/discovery/search", params={"query": "robotics"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["sources"]["TED"]["imported"] == 1
    assert body["sources"]["SAM.gov"]["status"] == "unavailable"
    assert len(client.get("/api/opportunities").json()) == 1


def test_combined_discovery_rejects_short_query(client):
    response = client.post("/api/discovery/search", params={"query": " "})
    assert response.status_code == 422
