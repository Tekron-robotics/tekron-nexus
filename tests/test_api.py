import hashlib
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.task_engine import register_task_artifact

from app import main


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_API_TOKEN", "test-owner-token-with-at-least-32-characters")
    monkeypatch.setattr(main, "DB_PATH", str(tmp_path / "nexus-test.db"))
    main.init_db()
    with TestClient(main.app, headers={"Authorization": "Bearer test-owner-token-with-at-least-32-characters"}) as test_client:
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


def test_task_api_persists_idempotent_work_and_approval_gate(client):
    payload = {
        "title": "Prepare buyer research",
        "objective": "Find and document qualified buyers",
        "requires_approval": True,
        "idempotency_key": "api-request-001",
    }
    first = client.post("/api/tasks", json=payload)
    second = client.post("/api/tasks", json=payload)
    assert first.status_code == 200
    assert second.json()["id"] == first.json()["id"]
    task_id = first.json()["id"]
    assert first.json()["status"] == "waiting_for_approval"
    assert client.get("/api/tasks").json()[0]["id"] == task_id
    assert client.post(f"/api/tasks/{task_id}/approve", json={"approved_by": "owner"}).status_code == 200
    detail = client.get(f"/api/tasks/{task_id}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "queued"
    assert any(event["event_type"] == "approval_granted" for event in detail.json()["events"])


def test_task_api_cancel_and_missing_task(client):
    created = client.post("/api/tasks", json={
        "title": "Research", "objective": "Research public sources"
    }).json()
    task_id = created["id"]
    assert client.post(f"/api/tasks/{task_id}/cancel").json()["status"] == "cancelled"
    assert client.get("/api/tasks/not-a-real-id").status_code == 404


def test_api_rejects_missing_and_invalid_bearer_tokens(client):
    response = client.get("/api/summary", headers={"Authorization": "Bearer wrong-token"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_api_fails_closed_when_owner_token_is_not_configured(client, monkeypatch):
    monkeypatch.delenv("NEXUS_API_TOKEN", raising=False)
    response = client.get("/api/summary")
    assert response.status_code == 503
    assert "NEXUS_API_TOKEN" in response.json()["detail"]


def test_dashboard_shell_and_health_remain_reachable_without_api_token(client):
    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200


def test_api_accepts_configured_owner_bearer_token(client):
    response = client.get(
        "/api/summary",
        headers={"Authorization": "Bearer test-owner-token-with-at-least-32-characters"},
    )
    assert response.status_code == 200


def test_dashboard_escapes_all_user_controlled_opportunity_fields(client):
    html = client.get("/").text
    assert "esc(o.title)" in html
    assert "esc(o.buyer||'—')" in html
    assert "esc(o.currency)" in html
    assert "esc(o.status)" in html
    assert "esc(o.verification)" in html


def test_task_artifact_is_listed_and_downloadable(client, tmp_path, monkeypatch):
    task = client.post("/api/tasks", json={
        "title": "Write a short report",
        "objective": "Save the report as a task artifact",
    }).json()
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir()
    filename = f"{task['id']}.md"
    payload = b"# NEXUS report\\nArtifact body.\\n"
    (artifact_dir / filename).write_bytes(payload)
    monkeypatch.setenv("NEXUS_ARTIFACTS_DIR", str(artifact_dir))
    artifact = register_task_artifact(
        main.DB_PATH, task["id"], name="NEXUS report.md",
        media_type="text/markdown", uri=filename,
        sha256=hashlib.sha256(payload).hexdigest(),
    )

    detail = client.get(f"/api/tasks/{task['id']}")
    assert detail.status_code == 200
    assert detail.json()["artifacts"][0]["id"] == artifact["id"]
    assert detail.json()["artifacts"][0]["verified"] is False

    download = client.get(
        f"/api/tasks/{task['id']}/artifacts/{artifact['id']}"
    )
    assert download.status_code == 200
    assert download.content == payload
    assert "NEXUS%20report.md" in download.headers["content-disposition"]


def test_task_api_pause_and_resume(client):
    task = client.post("/api/tasks", json={
        "title": "Pause from dashboard",
        "objective": "Verify authenticated pause and resume controls",
    }).json()
    task_id = task["id"]
    paused = client.post(f"/api/tasks/{task_id}/pause")
    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"
    resumed = client.post(f"/api/tasks/{task_id}/resume")
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "queued"
    assert client.post(f"/api/tasks/{task_id}/resume").status_code == 409


def test_dashboard_includes_task_console_and_controls(client):
    html = client.get("/").text
    assert 'id="task-form"' in html
    assert 'id="task-rows"' in html
    assert "loadTasks()" in html
    assert "data-action=\"pause\"" in html
    assert "data-action=\"resume\"" in html
    assert "data-action=\"download\"" in html


def test_dashboard_inline_javascript_parses_when_node_is_available():
    import re
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed in this test environment")
    html = main.dashboard()
    match = re.search(r"<script>(.*?)</script>", html, re.DOTALL)
    assert match
    result = subprocess.run(
        [node, "--check"], input=match.group(1), text=True, capture_output=True
    )
    assert result.returncode == 0, result.stderr


def test_task_console_has_manual_and_automatic_refresh(client):
    html = client.get("/").text
    assert "Refresh tasks" in html
    assert "setInterval(()=>loadTasks()" in html


def test_customer_api_tokens_get_isolated_workspaces(client):
    from app.tenants import tenant_db_path

    created = client.post("/api/admin/tenants", json={"name": "Customer Alpha"})
    assert created.status_code == 200
    tenant = created.json()
    assert tenant["api_token"]
    assert tenant["id"]

    tenant_headers = {"Authorization": "Bearer " + tenant["api_token"]}
    tenant_opportunity = client.post(
        "/api/opportunities",
        headers=tenant_headers,
        json={"title": "Customer-only opportunity", "buyer": "Alpha buyer"},
    )
    assert tenant_opportunity.status_code == 200

    tenant_list = client.get("/api/opportunities", headers=tenant_headers)
    owner_list = client.get("/api/opportunities")
    assert any(item["title"] == "Customer-only opportunity" for item in tenant_list.json())
    assert all(item["title"] != "Customer-only opportunity" for item in owner_list.json())

    tenant_task = client.post("/api/tasks", headers=tenant_headers, json={
        "title": "Tenant-only task",
        "objective": "Verify task queues are isolated",
    })
    assert tenant_task.status_code == 200
    tenant_tasks = client.get("/api/tasks", headers=tenant_headers).json()
    owner_tasks = client.get("/api/tasks").json()
    assert any(item["title"] == "Tenant-only task" for item in tenant_tasks)
    assert all(item["title"] != "Tenant-only task" for item in owner_tasks)
    assert client.get("/api/admin/tenants", headers=tenant_headers).status_code == 403
    assert Path(tenant_db_path(main.DB_PATH, tenant["id"])).is_file()

    listed = client.get("/api/admin/tenants")
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == tenant["id"]
    assert "token_hash" not in listed.json()[0]
    revoked = client.delete(f"/api/admin/tenants/{tenant['id']}")
    assert revoked.status_code == 200
    assert client.get("/api/opportunities", headers=tenant_headers).status_code == 401


def test_dashboard_includes_owner_tenant_management_controls(client):
    html = client.get("/").text
    assert 'id="tenant-admin"' in html
    assert 'id="tenant-form"' in html
    assert 'id="tenant-token"' in html
    assert "loadTenantAdmin()" in html
    assert "/api/admin/tenants" in html
    assert "Copy token" in html
    assert "Rotate token" in html


def test_owner_can_rotate_customer_token_from_api(client):
    tenant = client.post("/api/admin/tenants", json={"name": "Token Rotation Customer"}).json()
    old_headers = {"Authorization": "Bearer " + tenant["api_token"]}
    rotated = client.post(f"/api/admin/tenants/{tenant['id']}/rotate-token")
    assert rotated.status_code == 200
    new_token = rotated.json()["api_token"]
    assert new_token and new_token != tenant["api_token"]
    assert client.get("/api/opportunities", headers=old_headers).status_code == 401
    new_headers = {"Authorization": "Bearer " + new_token}
    assert client.get("/api/opportunities", headers=new_headers).status_code == 200
    assert client.post(
        f"/api/admin/tenants/{tenant['id']}/rotate-token", headers=new_headers
    ).status_code == 403


def test_tenant_monthly_task_limit_and_billing_status(client):
    from app.tenants import update_tenant_billing

    tenant = client.post("/api/admin/tenants", json={"name": "Quota Customer"}).json()
    update_tenant_billing(
        main.DB_PATH, tenant["id"], plan="starter",
        subscription_status="active", monthly_task_limit=1,
    )
    headers = {"Authorization": "Bearer " + tenant["api_token"]}
    first = client.post("/api/tasks", headers=headers, json={
        "title": "First task", "objective": "Use the only monthly task",
    })
    second = client.post("/api/tasks", headers=headers, json={
        "title": "Second task", "objective": "Exceed the monthly limit",
    })
    assert first.status_code == 200
    assert second.status_code == 429
    status = client.get("/api/billing/status", headers=headers)
    assert status.status_code == 200
    assert status.json()["plan"] == "starter"
    assert status.json()["tasks_used_this_month"] == 1
    assert status.json()["monthly_task_limit"] == 1


def test_billing_routes_stay_disabled_without_stripe_configuration(client, monkeypatch):
    tenant = client.post("/api/admin/tenants", json={"name": "Billing Disabled"}).json()
    headers = {"Authorization": "Bearer " + tenant["api_token"]}
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("NEXUS_PUBLIC_URL", raising=False)
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)
    plans = client.get("/api/billing/plans", headers=headers)
    assert plans.status_code == 200
    checkout = client.post("/api/billing/checkout", headers=headers, json={"plan": "starter"})
    assert checkout.status_code == 503
    webhook = client.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "invalid"})
    assert webhook.status_code == 503


def test_dashboard_includes_customer_billing_controls(client):
    html = client.get("/").text
    assert 'id="billing-panel"' in html
    assert 'id="billing-plan"' in html
    assert "Subscribe / upgrade" in html
    assert "Manage billing" in html
    assert "/api/billing/checkout" in html


def test_stripe_webhook_rejects_invalid_signature(client, monkeypatch):
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test")
    response = client.post(
        "/webhooks/stripe",
        content=b'{"type":"checkout.session.completed"}',
        headers={"stripe-signature": "not-a-valid-signature"},
    )
    assert response.status_code == 400
