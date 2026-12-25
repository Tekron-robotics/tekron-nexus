import stripe
import pytest

from app.billing import (
    BillingNotConfigured,
    create_billing_portal_session,
    create_checkout_session,
    handle_stripe_event,
)
from app.tenants import (
    create_tenant,
    get_tenant_by_id,
    get_tenant_for_token,
    init_tenant_registry,
)


def test_checkout_is_disabled_until_owner_configures_stripe(tmp_path, monkeypatch):
    owner_db = str(tmp_path / "owner.db")
    init_tenant_registry(owner_db)
    tenant = create_tenant(owner_db, "Billing Pilot")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("NEXUS_PUBLIC_URL", raising=False)
    with pytest.raises(BillingNotConfigured):
        create_checkout_session(owner_db, tenant["id"], "starter")


def test_checkout_creates_subscription_session_and_marks_workspace_pending(tmp_path, monkeypatch):
    owner_db = str(tmp_path / "owner.db")
    tenant = create_tenant(owner_db, "Paid Customer")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setenv("NEXUS_PUBLIC_URL", "https://nexus.example.com")
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return {"url": "https://checkout.stripe.com/c/pay_test"}

    monkeypatch.setattr(stripe.checkout.Session, "create", fake_create)
    url = create_checkout_session(owner_db, tenant["id"], "starter")
    saved = get_tenant_by_id(owner_db, tenant["id"])
    assert url == "https://checkout.stripe.com/c/pay_test"
    assert captured["mode"] == "subscription"
    assert captured["line_items"][0]["price_data"]["unit_amount"] == 2900
    assert captured["metadata"]["tenant_id"] == tenant["id"]
    assert saved["plan"] == "starter"
    assert saved["subscription_status"] == "pending"
    assert saved["monthly_task_limit"] == 100


def test_billing_portal_returns_customer_management_url(tmp_path, monkeypatch):
    from app.tenants import update_tenant_billing

    owner_db = str(tmp_path / "owner.db")
    tenant = create_tenant(owner_db, "Portal Customer")
    update_tenant_billing(
        owner_db, tenant["id"], plan="pro", subscription_status="active",
        monthly_task_limit=500, stripe_customer_id="cus_test",
    )
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setenv("NEXUS_PUBLIC_URL", "https://nexus.example.com")
    monkeypatch.setattr(
        stripe.billing_portal.Session, "create",
        lambda **kwargs: {"url": "https://billing.stripe.com/p/session_test"},
    )
    assert create_billing_portal_session(owner_db, tenant["id"]) == (
        "https://billing.stripe.com/p/session_test"
    )


def test_subscription_webhook_updates_plan_and_payment_status(tmp_path):
    from app.tenants import get_tenant_by_subscription

    owner_db = str(tmp_path / "owner.db")
    tenant = create_tenant(owner_db, "Webhook Customer")
    event = {
        "type": "customer.subscription.updated",
        "data": {"object": {
            "id": "sub_test",
            "customer": "cus_test",
            "status": "active",
            "current_period_end": 1798761600,
            "metadata": {"tenant_id": tenant["id"], "plan": "pro"},
        }},
    }
    assert handle_stripe_event(owner_db, event)
    saved = get_tenant_by_id(owner_db, tenant["id"])
    assert saved["plan"] == "pro"
    assert saved["subscription_status"] == "active"
    assert saved["stripe_customer_id"] == "cus_test"
    assert saved["stripe_subscription_id"] == "sub_test"
    assert get_tenant_by_subscription(owner_db, "sub_test")["id"] == tenant["id"]

    failed = {
        "type": "invoice.payment_failed",
        "data": {"object": {"subscription": "sub_test"}},
    }
    assert handle_stripe_event(owner_db, failed)
    assert get_tenant_by_id(owner_db, tenant["id"])["subscription_status"] == "past_due"


def test_checkout_completion_event_links_customer_and_subscription(tmp_path):
    owner_db = str(tmp_path / "owner.db")
    tenant = create_tenant(owner_db, "Checkout Webhook")
    event = {
        "type": "checkout.session.completed",
        "data": {"object": {
            "client_reference_id": tenant["id"],
            "customer": "cus_checkout",
            "subscription": "sub_checkout",
            "payment_status": "paid",
            "metadata": {"tenant_id": tenant["id"], "plan": "business"},
        }},
    }
    assert handle_stripe_event(owner_db, event)
    saved = get_tenant_by_id(owner_db, tenant["id"])
    assert saved["subscription_status"] == "active"
    assert saved["plan"] == "business"
    assert saved["stripe_customer_id"] == "cus_checkout"
    assert saved["stripe_subscription_id"] == "sub_checkout"


def test_active_subscription_cannot_create_duplicate_checkout(tmp_path, monkeypatch):
    from app.tenants import update_tenant_billing

    owner_db = str(tmp_path / "owner.db")
    tenant = create_tenant(owner_db, "Already Subscribed")
    update_tenant_billing(
        owner_db, tenant["id"], plan="starter", subscription_status="active",
        monthly_task_limit=100, stripe_customer_id="cus_existing",
    )
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setenv("NEXUS_PUBLIC_URL", "https://nexus.example.com")
    with pytest.raises(ValueError, match="Use Manage billing"):
        create_checkout_session(owner_db, tenant["id"], "pro")
