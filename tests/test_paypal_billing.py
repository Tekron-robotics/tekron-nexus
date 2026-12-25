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


def test_webhook_requires_registered_webhook(monkeypatch):
    import asyncio
    monkeypatch.delenv("NEXUS_PAYPAL_WEBHOOK_ID", raising=False)
    monkeypatch.setenv("NEXUS_DB", str(monkeypatch.tmpdir) if hasattr(monkeypatch, "tmpdir") else "test-billing.db")
    init_billing_db()
    assert asyncio.run(_verify_webhook({}, {})) is False
