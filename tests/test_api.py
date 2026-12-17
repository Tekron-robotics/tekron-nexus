import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", str(tmp_path / "nexus-test.db"))
    main.init_db()
    with TestClient(main.app) as test_client:
        yield test_client


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_opportunity_create_duplicate_and_status(client):
    payload = {
        "title": "Autonomous inspection robot procurement",
        "buyer": "Example public utility",
        "source_url": "https://example.gov/opportunity/123",
        "estimated_value": 250000,
        "currency": "USD",
        "verification": "unverified",
    }
    created = client.post("/api/opportunities", json=payload)
    assert created.status_code == 200
    opportunity_id = created.json()["id"]
    assert created.json()["score"] > 0
    assert client.post("/api/opportunities", json=payload).status_code == 409

    changed = client.patch(
        f"/api/opportunities/{opportunity_id}/status",
        json={"status": "researching"},
    )
    assert changed.status_code == 200
    assert changed.json()["status"] == "researching"


def test_contact_and_outreach_are_persisted_as_drafts(client):
    opportunity = client.post(
        "/api/opportunities",
        json={"title": "Robotics service contract"},
    ).json()

    contact = client.post(
        "/api/contacts",
        json={
            "opportunity_id": opportunity["id"],
            "name": "Procurement Office",
            "organization": "Example Utility",
        },
    )
    assert contact.status_code == 200

    outreach = client.post(
        "/api/outreach",
        json={
            "opportunity_id": opportunity["id"],
            "contact_id": contact.json()["id"],
            "subject": "Introduction to Tekron Robotics",
            "body": "Draft message for review.",
        },
    )
    assert outreach.status_code == 200
    assert outreach.json()["status"] == "draft"
    assert client.get("/api/outreach").json()[0]["status"] == "draft"


def test_outreach_rejects_contact_from_another_opportunity(client):
    first = client.post("/api/opportunities", json={"title": "First opportunity"}).json()
    second = client.post("/api/opportunities", json={"title": "Second opportunity"}).json()
    contact = client.post(
        "/api/contacts",
        json={"opportunity_id": first["id"], "name": "Buyer"},
    ).json()

    response = client.post(
        "/api/outreach",
        json={
            "opportunity_id": second["id"],
            "contact_id": contact["id"],
            "subject": "Test",
            "body": "Should not be accepted.",
        },
    )
    assert response.status_code == 400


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
