import sqlite3

from fastapi import HTTPException

from app.paypal_billing import PLAN_CATALOG, init_billing_db, _verify_webhook


def test_plan_catalog_has_fixed_monthly_quotas():
    assert PLAN_CATALOG["starter"] == {"name": "Starter", "price": "29.00", "monthly_task_limit": 100}
    assert PLAN_CATALOG["pro"]["monthly_task_limit"] == 500
    assert PLAN_CATALOG["business"]["monthly_task_limit"] == 2000


def test_billing_schema_is_idempotent(tmp_path, monkeypatch):
    db_path = str(tmp_path / "nexus.db")
    monkeypatch.setenv("NEXUS_DB", db_path)
    init_billing_db()
    init_billing_db()
    with sqlite3.connect(db_path) as con:
        tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"nexus_billing_signups", "nexus_paypal_config", "nexus_paypal_plans", "nexus_paypal_events"} <= tables


def test_webhook_requires_registered_webhook(monkeypatch, tmp_path):
    import asyncio
    monkeypatch.delenv("NEXUS_PAYPAL_WEBHOOK_ID", raising=False)
    monkeypatch.setenv("NEXUS_DB", str(tmp_path / "billing.db"))
    init_billing_db()
    assert asyncio.run(_verify_webhook({}, {})) is False


def test_active_payment_event_reactivates_suspended_workspace():
    from app.paypal_billing import _apply_tenant_subscription_status

    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE nexus_tenants(id TEXT PRIMARY KEY, active INTEGER, subscription_status TEXT)")
    con.execute("INSERT INTO nexus_tenants VALUES('tenant-1',0,'suspended')")
    _apply_tenant_subscription_status(con, "tenant-1", "active")
    row = con.execute("SELECT active,subscription_status FROM nexus_tenants WHERE id='tenant-1'").fetchone()
    assert row == (1, "active")


def test_past_due_payment_does_not_reactivate_revoked_workspace():
    from app.paypal_billing import _apply_tenant_subscription_status

    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE nexus_tenants(id TEXT PRIMARY KEY, active INTEGER, subscription_status TEXT)")
    con.execute("INSERT INTO nexus_tenants VALUES('tenant-1',0,'suspended')")
    _apply_tenant_subscription_status(con, "tenant-1", "past_due")
    row = con.execute("SELECT active,subscription_status FROM nexus_tenants WHERE id='tenant-1'").fetchone()
    assert row == (0, "past_due")

def test_webhook_signature_success_requires_paypal_verification(monkeypatch, tmp_path):
    import asyncio
    import app.paypal_billing as billing

    monkeypatch.setenv("NEXUS_DB", str(tmp_path / "billing.db"))
    monkeypatch.setenv("NEXUS_PAYPAL_WEBHOOK_ID", "sandbox-webhook-id")
    async def verified_request(method, path, body=None, request_id=None):
        assert method == "POST"
        assert path == "/v1/notifications/verify-webhook-signature"
        assert body["webhook_id"] == "sandbox-webhook-id"
        return {"verification_status": "SUCCESS"}
    monkeypatch.setattr(billing, "_paypal_request", verified_request)
    headers = {
        "paypal-auth-algo": "SHA256withRSA",
        "paypal-cert-url": "https://api-m.sandbox.paypal.com/cert",
        "paypal-transmission-id": "transmission-1",
        "paypal-transmission-sig": "signature",
        "paypal-transmission-time": "2026-12-25T00:00:00Z",
    }
    assert asyncio.run(billing._verify_webhook({"id": "evt-1"}, headers)) is True


def test_webhook_signature_rejects_incomplete_headers(monkeypatch, tmp_path):
    import asyncio
    import app.paypal_billing as billing

    monkeypatch.setenv("NEXUS_DB", str(tmp_path / "billing.db"))
    monkeypatch.setenv("NEXUS_PAYPAL_WEBHOOK_ID", "sandbox-webhook-id")
    async def must_not_call(*args, **kwargs):
        raise AssertionError("PayPal verification must not run with incomplete headers")
    monkeypatch.setattr(billing, "_paypal_request", must_not_call)
    assert asyncio.run(billing._verify_webhook({"id": "evt-1"}, {})) is False


def test_checkout_refuses_to_start_without_public_https(monkeypatch):
    import asyncio
    from app.paypal_billing import checkout, CheckoutIn

    monkeypatch.delenv("NEXUS_PUBLIC_URL", raising=False)
    async def must_not_call(*args, **kwargs):
        raise AssertionError("Checkout must not contact PayPal before HTTPS is configured")
    import app.paypal_billing as billing
    monkeypatch.setattr(billing, "_ensure_paypal_catalog", must_not_call)
    try:
        asyncio.run(checkout(
            CheckoutIn(business_name="Test Workspace", email="owner@example.com", plan="starter"),
            request=None,
        ))
    except HTTPException as exc:
        assert exc.status_code == 503
        assert "HTTPS" in exc.detail
    else:
        raise AssertionError("Checkout should be blocked without public HTTPS")


def test_activation_rejects_unapproved_paypal_subscription(monkeypatch):
    import asyncio
    import app.paypal_billing as billing

    async def pending_subscription(*args, **kwargs):
        return {"status": "APPROVAL_PENDING", "custom_id": "signup-1"}
    monkeypatch.setattr(billing, "_paypal_request", pending_subscription)
    try:
        asyncio.run(billing.activate_subscription(
            billing.ActivateIn(subscription_id="I-SANDBOX123", state="x" * 40)
        ))
    except HTTPException as exc:
        assert exc.status_code == 402
        assert "not confirmed" in exc.detail
    else:
        raise AssertionError("An unapproved subscription must never provision a workspace")


def test_webhook_event_deduplication_is_idempotent(monkeypatch, tmp_path):
    import asyncio
    import sqlite3
    import app.paypal_billing as billing

    db_path = str(tmp_path / "billing.db")
    monkeypatch.setenv("NEXUS_DB", db_path)
    billing.init_billing_db()
    async def verified(*args, **kwargs):
        return True
    monkeypatch.setattr(billing, "_verify_webhook", verified)

    class FakeRequest:
        headers = {}
        async def json(self):
            return {"id": "evt-duplicate", "event_type": "BILLING.SUBSCRIPTION.ACTIVATED",
                    "resource": {"id": "I-UNKNOWN"}}

    first = asyncio.run(billing.paypal_webhook(FakeRequest()))
    second = asyncio.run(billing.paypal_webhook(FakeRequest()))
    assert first == {"received": True}
    assert second == {"received": True, "duplicate": True}
    with sqlite3.connect(db_path) as con:
        assert con.execute(
            "SELECT COUNT(*) FROM nexus_paypal_events WHERE event_id='evt-duplicate'"
        ).fetchone()[0] == 1

