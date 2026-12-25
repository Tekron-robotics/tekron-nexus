"""Optional Stripe Checkout and webhook integration. Disabled until secrets are configured."""
import os
from datetime import datetime, timezone
from urllib.parse import urlsplit
from typing import Any

import stripe

from app.plans import PLANS
from app.tenants import (
    get_tenant_by_id,
    get_tenant_by_subscription,
    update_tenant_billing,
)


class BillingNotConfigured(RuntimeError):
    pass


def _billing_config() -> tuple[str, str]:
    secret = os.getenv("STRIPE_SECRET_KEY", "").strip()
    public_url = os.getenv("NEXUS_PUBLIC_URL", "").strip().rstrip("/")
    if not secret or not public_url:
        raise BillingNotConfigured(
            "Billing is not enabled. The owner must configure STRIPE_SECRET_KEY and NEXUS_PUBLIC_URL."
        )
    parsed = urlsplit(public_url)
    if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise BillingNotConfigured("NEXUS_PUBLIC_URL must be a clean public base URL without credentials, query, or fragment.")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}:
        raise BillingNotConfigured("NEXUS_PUBLIC_URL must use HTTPS for public checkout.")
    return secret, public_url


def create_checkout_session(owner_db_path: str, tenant_id: str, plan_key: str) -> str:
    plan = PLANS.get(plan_key)
    if not plan or not plan.get("checkout_enabled"):
        raise ValueError("Choose a supported paid plan.")
    tenant = get_tenant_by_id(owner_db_path, tenant_id)
    if not tenant or not tenant["active"]:
        raise ValueError("Customer workspace is not active.")
    if tenant["subscription_status"] in {"active", "trialing", "past_due", "unpaid", "incomplete", "paused"}:
        raise ValueError("This workspace already has a Stripe customer or subscription. Use Manage billing.")

    secret, public_url = _billing_config()
    stripe.api_key = secret
    metadata = {"tenant_id": tenant_id, "plan": plan_key}
    params: dict[str, Any] = {
        "mode": "subscription",
        "line_items": [{
            "price_data": {
                "currency": "usd",
                "unit_amount": plan["price_cents"],
                "product_data": {
                    "name": f"TEKRON NEXUS {plan['name']}",
                    "description": "Monthly TEKRON NEXUS workspace subscription",
                },
                "recurring": {"interval": "month"},
            },
            "quantity": 1,
        }],
        "success_url": f"{public_url}/?billing=success",
        "cancel_url": f"{public_url}/?billing=cancel",
        "client_reference_id": tenant_id,
        "metadata": metadata,
        "subscription_data": {"metadata": metadata},
    }
    if tenant.get("stripe_customer_id"):
        params["customer"] = tenant["stripe_customer_id"]
    session = stripe.checkout.Session.create(**params)
    checkout_url = session.get("url")
    if not checkout_url:
        raise RuntimeError("Stripe did not return a Checkout URL.")
    update_tenant_billing(
        owner_db_path, tenant_id, plan=plan_key, subscription_status="pending",
        monthly_task_limit=plan["monthly_task_limit"],
    )
    return checkout_url


def create_billing_portal_session(owner_db_path: str, tenant_id: str) -> str:
    tenant = get_tenant_by_id(owner_db_path, tenant_id)
    if not tenant or not tenant.get("stripe_customer_id"):
        raise ValueError("No Stripe customer is linked to this workspace.")
    secret, public_url = _billing_config()
    stripe.api_key = secret
    session = stripe.billing_portal.Session.create(
        customer=tenant["stripe_customer_id"],
        return_url=f"{public_url}/",
    )
    portal_url = session.get("url")
    if not portal_url:
        raise RuntimeError("Stripe did not return a billing portal URL.")
    return portal_url


def _period_end(value: Any) -> str | None:
    if not value:
        return None
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def handle_stripe_event(owner_db_path: str, event: Any) -> bool:
    """Apply subscription lifecycle events using tenant IDs carried in Stripe metadata."""
    event_type = event.get("type", "")
    obj = event.get("data", {}).get("object", {})
    metadata = obj.get("metadata") or {}
    tenant_id = metadata.get("tenant_id") or obj.get("client_reference_id")
    subscription_id = obj.get("subscription") or obj.get("id")

    if event_type.startswith("customer.subscription."):
        tenant_id = tenant_id or (
            (get_tenant_by_subscription(owner_db_path, str(subscription_id)) or {}).get("id")
        )
        if not tenant_id:
            return False
        current = get_tenant_by_id(owner_db_path, tenant_id)
        plan_key = metadata.get("plan") or (current or {}).get("plan") or "pilot"
        plan = PLANS.get(plan_key, PLANS["pilot"])
        status = "canceled" if event_type == "customer.subscription.deleted" else str(obj.get("status") or "pending")
        customer_id = obj.get("customer")
        sub_id = obj.get("id")
        return update_tenant_billing(
            owner_db_path, tenant_id, plan=plan_key, subscription_status=status,
            monthly_task_limit=plan["monthly_task_limit"],
            stripe_customer_id=str(customer_id) if customer_id else None,
            stripe_subscription_id=str(sub_id) if sub_id else None,
            billing_period_end=_period_end(obj.get("current_period_end")),
        )

    if event_type == "checkout.session.completed":
        if not tenant_id:
            return False
        plan_key = metadata.get("plan", "pilot")
        plan = PLANS.get(plan_key, PLANS["pilot"])
        payment_status = obj.get("payment_status")
        status = "active" if payment_status in {"paid", "no_payment_required"} else "pending"
        customer_id = obj.get("customer")
        sub_id = obj.get("subscription")
        return update_tenant_billing(
            owner_db_path, tenant_id, plan=plan_key, subscription_status=status,
            monthly_task_limit=plan["monthly_task_limit"],
            stripe_customer_id=str(customer_id) if customer_id else None,
            stripe_subscription_id=str(sub_id) if sub_id else None,
        )

    if event_type in {"invoice.payment_failed", "invoice.paid"}:
        tenant = get_tenant_by_subscription(owner_db_path, str(subscription_id))
        if not tenant:
            return False
        plan_key = tenant.get("plan") or "pilot"
        plan = PLANS.get(plan_key, PLANS["pilot"])
        status = "past_due" if event_type == "invoice.payment_failed" else "active"
        return update_tenant_billing(
            owner_db_path, tenant["id"], plan=plan_key,
            subscription_status=status, monthly_task_limit=plan["monthly_task_limit"],
        )
    return True
