"""PayPal subscription checkout and verified webhook handling for TEKRON NEXUS.

No SDK or monthly payment gateway subscription is required. PayPal transaction fees still apply.
"""
from __future__ import annotations

import os
import sqlite3
import uuid
import secrets
import hashlib
import hmac
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from app.tenants import create_tenant, rotate_tenant_token, tenant_db_path

router = APIRouter()
_workspace_initializer = None
PLAN_CATALOG = {
    "starter": {"name": "Starter", "price": "29.00", "monthly_task_limit": 100},
    "pro": {"name": "Pro", "price": "99.00", "monthly_task_limit": 500},
    "business": {"name": "Business", "price": "299.00", "monthly_task_limit": 2000},
}


def set_workspace_initializer(callback) -> None:
    global _workspace_initializer
    _workspace_initializer = callback


def _db_path() -> str:
    return os.getenv("NEXUS_DB", "nexus.db")


def _connect():
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    return con


def init_billing_db() -> None:
    with _connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS nexus_billing_signups(
            id TEXT PRIMARY KEY, business_name TEXT NOT NULL, email TEXT NOT NULL,
            plan TEXT NOT NULL, created_at TEXT NOT NULL,
            paypal_subscription_id TEXT UNIQUE, status TEXT NOT NULL DEFAULT 'created',
            tenant_id TEXT, activation_nonce_hash TEXT
        );
        CREATE TABLE IF NOT EXISTS nexus_paypal_config(
            config_key TEXT PRIMARY KEY, config_value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS nexus_paypal_plans(
            plan_code TEXT PRIMARY KEY, paypal_plan_id TEXT NOT NULL UNIQUE,
            price TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS nexus_paypal_events(
            event_id TEXT PRIMARY KEY, event_type TEXT NOT NULL,
            subscription_id TEXT, received_at TEXT NOT NULL
        );
        """)
        columns = {row[1] for row in con.execute("PRAGMA table_info(nexus_billing_signups)")}
        if "activation_nonce_hash" not in columns:
            con.execute("ALTER TABLE nexus_billing_signups ADD COLUMN activation_nonce_hash TEXT")


def _paypal_base() -> str:
    return "https://api-m.sandbox.paypal.com" if os.getenv("NEXUS_PAYPAL_MODE", "sandbox").lower() != "live" else "https://api-m.paypal.com"


async def _access_token(client: httpx.AsyncClient) -> str:
    client_id = os.getenv("NEXUS_PAYPAL_CLIENT_ID", "").strip()
    secret = os.getenv("NEXUS_PAYPAL_CLIENT_SECRET", "").strip()
    if not client_id or not secret:
        raise HTTPException(503, "PayPal is not configured. Set NEXUS_PAYPAL_CLIENT_ID and NEXUS_PAYPAL_CLIENT_SECRET.")
    response = await client.post(
        _paypal_base() + "/v1/oauth2/token",
        auth=(client_id, secret),
        data={"grant_type": "client_credentials"},
        headers={"Accept": "application/json", "Accept-Language": "en_US"},
    )
    if response.is_error:
        raise HTTPException(502, "PayPal authentication failed. Check the configured API credentials and mode.")
    return response.json()["access_token"]


async def _paypal_request(method: str, path: str, body: dict | None = None, request_id: str | None = None) -> dict:
    async with httpx.AsyncClient(timeout=25) as client:
        token = await _access_token(client)
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        if request_id:
            headers["PayPal-Request-Id"] = request_id
        response = await client.request(method, _paypal_base() + path, json=body, headers=headers)
        if response.is_error:
            detail = response.json().get("message", "PayPal request failed") if response.content else "PayPal request failed"
            raise HTTPException(502, f"PayPal error: {detail}")
        return response.json() if response.content else {}


def _config(key: str) -> str | None:
    with _connect() as con:
        row = con.execute("SELECT config_value FROM nexus_paypal_config WHERE config_key=?", (key,)).fetchone()
    return row["config_value"] if row else None


def _set_config(key: str, value: str) -> None:
    with _connect() as con:
        con.execute("INSERT INTO nexus_paypal_config(config_key,config_value) VALUES(?,?) ON CONFLICT(config_key) DO UPDATE SET config_value=excluded.config_value", (key, value))


async def _ensure_paypal_catalog() -> dict[str, str]:
    product_id = _config("product_id")
    if not product_id:
        product = await _paypal_request("POST", "/v1/catalogs/products", {
            "name": "TEKRON NEXUS", "description": "Business research and opportunity intelligence workspace",
            "type": "SERVICE", "category": "SOFTWARE"
        }, str(uuid.uuid4()))
        product_id = product["id"]
        _set_config("product_id", product_id)
    ids = {}
    for code, plan in PLAN_CATALOG.items():
        with _connect() as con:
            row = con.execute("SELECT paypal_plan_id,price FROM nexus_paypal_plans WHERE plan_code=?", (code,)).fetchone()
        if row and row["price"] == plan["price"]:
            ids[code] = row["paypal_plan_id"]
            continue
        created = await _paypal_request("POST", "/v1/billing/plans", {
            "product_id": product_id,
            "name": f"TEKRON NEXUS {plan['name']} Monthly",
            "description": f"{plan['monthly_task_limit']} task allowance per billing month",
            "status": "ACTIVE",
            "billing_cycles": [{
                "frequency": {"interval_unit": "MONTH", "interval_count": 1},
                "tenure_type": "REGULAR", "sequence": 1, "total_cycles": 0,
                "pricing_scheme": {"fixed_price": {"value": plan["price"], "currency_code": "USD"}}
            }],
            "payment_preferences": {
                "auto_bill_outstanding": True,
                "setup_fee_failure_action": "CANCEL",
                "payment_failure_threshold": 3
            }
        }, str(uuid.uuid4()))
        with _connect() as con:
            con.execute("INSERT INTO nexus_paypal_plans(plan_code,paypal_plan_id,price) VALUES(?,?,?) ON CONFLICT(plan_code) DO UPDATE SET paypal_plan_id=excluded.paypal_plan_id,price=excluded.price", (code, created["id"], plan["price"]))
        ids[code] = created["id"]
    return ids


class CheckoutIn(BaseModel):
    business_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=254)
    plan: str




@router.post("/api/admin/billing/paypal/setup")
async def setup_paypal_billing(request: Request):
    if not getattr(request.state, "is_owner", False):
        raise HTTPException(403, "Only the owner can configure PayPal billing.")
    base = os.getenv("NEXUS_PUBLIC_URL", "").rstrip("/")
    if not base.startswith("https://"):
        raise HTTPException(400, "Set NEXUS_PUBLIC_URL to the public HTTPS domain first.")
    plans = await _ensure_paypal_catalog()
    webhook_id = os.getenv("NEXUS_PAYPAL_WEBHOOK_ID") or _config("webhook_id")
    if not webhook_id:
        created = await _paypal_request("POST", "/v1/notifications/webhooks", {
            "url": base + "/billing/webhook",
            "event_types": [{"name": name} for name in [
                "BILLING.SUBSCRIPTION.ACTIVATED", "BILLING.SUBSCRIPTION.SUSPENDED",
                "BILLING.SUBSCRIPTION.CANCELLED", "BILLING.SUBSCRIPTION.EXPIRED",
                "BILLING.SUBSCRIPTION.PAYMENT.FAILED", "PAYMENT.SALE.COMPLETED",
                "PAYMENT.SALE.REFUNDED",
                "PAYMENT.SALE.REVERSED"
            ]]
        }, str(uuid.uuid4()))
        webhook_id = created["id"]
        _set_config("webhook_id", webhook_id)
    return {"provider": "paypal", "mode": os.getenv("NEXUS_PAYPAL_MODE", "sandbox"),
            "product_created": True, "plan_ids": plans, "webhook_id": webhook_id,
            "webhook_url": base + "/billing/webhook"}


@router.get("/billing", response_class=HTMLResponse)
def billing_page():
    return HTMLResponse("""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>TEKRON NEXUS Plans</title><style>body{font:16px Arial;background:#101216;color:#eee;max-width:850px;margin:40px auto;padding:20px}h1{color:#ff792e}.plans{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px}.plan{background:#1b2028;border:1px solid #444;padding:18px;border-radius:10px}button{background:#f36b21;border:0;padding:12px 18px;font-weight:bold;cursor:pointer}input,select{display:block;width:100%;padding:11px;margin:8px 0 16px;background:#11151a;color:white;border:1px solid #555;box-sizing:border-box}.muted{color:#abb}</style></head><body><h1>TEKRON NEXUS</h1><p>Research and opportunity intelligence for businesses.</p><div class=plans><div class=plan><h2>Starter</h2><h3>$29/month</h3><p>100 tasks per month</p></div><div class=plan><h2>Pro</h2><h3>$99/month</h3><p>500 tasks per month</p></div><div class=plan><h2>Business</h2><h3>$299/month</h3><p>2,000 tasks per month</p></div></div><h2>Start subscription</h2><form id=f><label>Business / workspace name</label><input name=business_name required minlength=2><label>Billing email</label><input name=email type=email required><label>Plan</label><select name=plan><option value=starter>Starter — $29/month</option><option value=pro>Pro — $99/month</option><option value=business>Business — $299/month</option></select><button>Continue securely with PayPal</button></form><p class=muted id=msg>Subscriptions renew monthly. Cancel through PayPal or contact Tekron. Research results require independent verification.</p><script>document.getElementById('f').addEventListener('submit',async e=>{e.preventDefault();let m=document.getElementById('msg');m.textContent='Connecting to PayPal...';let d=Object.fromEntries(new FormData(e.target));let r=await fetch('/billing/checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});let j=await r.json();if(!r.ok){m.textContent=j.detail||'Checkout unavailable';return}location.href=j.approval_url})</script></body></html>""")


@router.post("/billing/checkout")
async def checkout(data: CheckoutIn, request: Request):
    if "@" not in data.email or "." not in data.email.rsplit("@", 1)[-1]:
        raise HTTPException(400, "Enter a valid billing email address.")
    code = data.plan.lower().strip()
    if code not in PLAN_CATALOG:
        raise HTTPException(400, "Choose a valid subscription plan.")
    if not os.getenv("NEXUS_PUBLIC_URL", "").startswith("https://"):
        raise HTTPException(503, "Secure public HTTPS deployment is required before checkout can start.")
    plan_ids = await _ensure_paypal_catalog()
    signup_id = str(uuid.uuid4())
    activation_state = secrets.token_urlsafe(32)
    activation_hash = hashlib.sha256(activation_state.encode('utf-8')).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as con:
        con.execute("INSERT INTO nexus_billing_signups(id,business_name,email,plan,created_at,activation_nonce_hash) VALUES(?,?,?,?,?,?)",
                    (signup_id, data.business_name.strip(), str(data.email).lower(), code, now, activation_hash))
    base = os.getenv("NEXUS_PUBLIC_URL").rstrip("/")
    sub = await _paypal_request("POST", "/v1/billing/subscriptions", {
        "plan_id": plan_ids[code], "custom_id": signup_id,
        "subscriber": {"email_address": str(data.email).lower()},
        "application_context": {
            "brand_name": "TEKRON NEXUS", "locale": "en-US",
            "shipping_preference": "NO_SHIPPING", "user_action": "SUBSCRIBE_NOW",
            "return_url": base + "/billing/complete?state=" + activation_state,
            "cancel_url": base + "/billing?cancelled=1"
        }
    }, signup_id)
    with _connect() as con:
        con.execute("UPDATE nexus_billing_signups SET paypal_subscription_id=?,status='approval_pending' WHERE id=?", (sub["id"], signup_id))
    approval = next((x["href"] for x in sub.get("links", []) if x.get("rel") == "approve"), None)
    if not approval:
        raise HTTPException(502, "PayPal did not return an approval link.")
    return {"approval_url": approval, "subscription_id": sub["id"]}


async def _verify_webhook(event: dict, headers) -> bool:
    webhook_id = os.getenv("NEXUS_PAYPAL_WEBHOOK_ID") or _config("webhook_id")
    if not webhook_id:
        return False
    payload = {
        "auth_algo": headers.get("paypal-auth-algo"),
        "cert_url": headers.get("paypal-cert-url"),
        "transmission_id": headers.get("paypal-transmission-id"),
        "transmission_sig": headers.get("paypal-transmission-sig"),
        "transmission_time": headers.get("paypal-transmission-time"),
        "webhook_id": webhook_id, "webhook_event": event
    }
    if not all(payload.get(k) for k in ("auth_algo","cert_url","transmission_id","transmission_sig","transmission_time")):
        return False
    result = await _paypal_request("POST", "/v1/notifications/verify-webhook-signature", payload)
    return result.get("verification_status") == "SUCCESS"


def _apply_tenant_subscription_status(con, tenant_id: str, status: str) -> None:
    """Apply a verified PayPal subscription state to the customer workspace."""
    if status in {"suspended", "cancelled", "expired", "refunded", "reversed"}:
        con.execute("UPDATE nexus_tenants SET active=0,subscription_status=? WHERE id=?", (status, tenant_id))
    elif status == "active":
        # A verified resume/renewal must restore a workspace previously suspended for non-payment.
        con.execute("UPDATE nexus_tenants SET active=1,subscription_status='active' WHERE id=?", (tenant_id,))
    elif status == "past_due":
        con.execute("UPDATE nexus_tenants SET subscription_status='past_due' WHERE id=?", (tenant_id,))


@router.post("/billing/webhook")
async def paypal_webhook(request: Request):
    event = await request.json()
    if not await _verify_webhook(event, request.headers):
        raise HTTPException(400, "PayPal webhook signature verification failed.")
    event_id = event.get("id")
    event_type = event.get("event_type", "")
    resource = event.get("resource") or {}
    subscription_id = resource.get("id") if event_type.startswith("BILLING.SUBSCRIPTION.") else resource.get("billing_agreement_id")
    if not event_id:
        raise HTTPException(400, "PayPal event ID is missing.")
    with _connect() as con:
        try:
            con.execute("INSERT INTO nexus_paypal_events(event_id,event_type,subscription_id,received_at) VALUES(?,?,?,?)",
                        (event_id, event_type, subscription_id, datetime.now(timezone.utc).isoformat()))
        except sqlite3.IntegrityError:
            return {"received": True, "duplicate": True}
        signup = con.execute("SELECT * FROM nexus_billing_signups WHERE paypal_subscription_id=?", (subscription_id,)).fetchone() if subscription_id else None
        if signup:
            tenant_id = signup["tenant_id"]
            status_map = {
                "BILLING.SUBSCRIPTION.ACTIVATED": "active",
                "BILLING.SUBSCRIPTION.SUSPENDED": "suspended",
                "BILLING.SUBSCRIPTION.CANCELLED": "cancelled",
                "BILLING.SUBSCRIPTION.EXPIRED": "expired",
                "BILLING.SUBSCRIPTION.PAYMENT.FAILED": "past_due",
                "PAYMENT.SALE.COMPLETED": "active",
                "PAYMENT.SALE.REFUNDED": "refunded",
                "PAYMENT.SALE.REVERSED": "reversed",
            }
            new_status = status_map.get(event_type)
            if new_status:
                con.execute("UPDATE nexus_billing_signups SET status=? WHERE id=?", (new_status, signup["id"]))
                if tenant_id:
                    _apply_tenant_subscription_status(con, tenant_id, new_status)
    return {"received": True}


@router.get("/billing/complete", response_class=HTMLResponse)
def billing_complete_page():
    return HTMLResponse("""<!doctype html><html><head><meta charset=utf-8><title>TEKRON NEXUS activation</title></head><body style='font:16px Arial;background:#101216;color:#eee;padding:30px'><h1 style='color:#ff792e'>TEKRON NEXUS</h1><h2>Confirming subscription…</h2><p id=m>Please keep this page open.</p><textarea id=t rows=4 style='width:100%;display:none'></textarea><script>let params=new URLSearchParams(location.search);let id=params.get('subscription_id');let state=params.get('state');if(!id||!state){document.getElementById('m').textContent='Subscription reference missing. Contact Tekron support.'}else fetch('/billing/activate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({subscription_id:id,state:state})}).then(async r=>{let j=await r.json();if(!r.ok)throw new Error(j.detail||'Activation failed');document.getElementById('m').textContent='Workspace activated. Copy and securely save your private access token. It will not be shown again unless you repeat this activation link.';let t=document.getElementById('t');t.value=j.api_token;t.style.display='block'}).catch(e=>document.getElementById('m').textContent=e.message)</script></body></html>""")


class ActivateIn(BaseModel):
    subscription_id: str = Field(min_length=5, max_length=128)
    state: str = Field(min_length=32, max_length=128)


@router.post("/billing/activate")
async def activate_subscription(data: ActivateIn):
    sub = await _paypal_request("GET", "/v1/billing/subscriptions/" + data.subscription_id)
    if sub.get("status") != "ACTIVE":
        raise HTTPException(402, "PayPal has not confirmed an active subscription. Complete approval or contact support.")
    signup_id = sub.get("custom_id")
    if not signup_id:
        raise HTTPException(400, "Subscription is not linked to a NEXUS signup.")
    with _connect() as con:
        signup = con.execute("SELECT * FROM nexus_billing_signups WHERE id=? AND paypal_subscription_id=?", (signup_id, data.subscription_id)).fetchone()
    if not signup or not hmac.compare_digest(signup["activation_nonce_hash"] or "", hashlib.sha256(data.state.encode("utf-8")).hexdigest()):
        raise HTTPException(404, "NEXUS signup was not found.")
    if _workspace_initializer is None:
        raise HTTPException(503, "Workspace provisioning is not ready.")
    plan = PLAN_CATALOG[signup["plan"]]
    if signup["tenant_id"]:
        token = rotate_tenant_token(_db_path(), signup["tenant_id"])
        if not token:
            raise HTTPException(409, "Workspace is no longer active. Contact support.")
        return {"status": "active", "api_token": token, "plan": signup["plan"]}
    tenant = create_tenant(_db_path(), signup["business_name"])
    try:
        _workspace_initializer(tenant_db_path(_db_path(), tenant["id"]))
        with _connect() as con:
            con.execute("""UPDATE nexus_tenants SET plan=?,subscription_status='active',monthly_task_limit=?,
                        paypal_subscription_id=?,payment_provider='paypal' WHERE id=?""",
                        (signup["plan"], plan["monthly_task_limit"], data.subscription_id, tenant["id"]))
            con.execute("UPDATE nexus_billing_signups SET tenant_id=?,status='active' WHERE id=?", (tenant["id"], signup_id))
    except Exception:
        with _connect() as con:
            con.execute("UPDATE nexus_tenants SET active=0 WHERE id=?", (tenant["id"],))
        raise HTTPException(500, "Payment was confirmed but workspace setup failed. Contact Tekron support; do not pay again.")
    return {"status": "active", "api_token": tenant["api_token"], "plan": signup["plan"]}
