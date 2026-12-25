"""Owner-managed API-key tenants with separate SQLite workspaces."""
import hashlib
import os
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def init_tenant_registry(owner_db_path: str) -> None:
    Path(owner_db_path).parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(owner_db_path) as con:
        con.execute(
            """CREATE TABLE IF NOT EXISTS nexus_tenants(
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                plan TEXT NOT NULL DEFAULT 'pilot',
                subscription_status TEXT NOT NULL DEFAULT 'manual',
                monthly_task_limit INTEGER NOT NULL DEFAULT 25,
                stripe_customer_id TEXT,
                stripe_subscription_id TEXT,
                billing_period_end TEXT
            )"""
        )
        columns = {row[1] for row in con.execute("PRAGMA table_info(nexus_tenants)")}
        migrations = {
            "plan": "TEXT NOT NULL DEFAULT 'pilot'",
            "subscription_status": "TEXT NOT NULL DEFAULT 'manual'",
            "monthly_task_limit": "INTEGER NOT NULL DEFAULT 25",
            "stripe_customer_id": "TEXT",
            "stripe_subscription_id": "TEXT",
            "billing_period_end": "TEXT",
            "paypal_subscription_id": "TEXT",
            "payment_provider": "TEXT",
        }
        for column, definition in migrations.items():
            if column not in columns:
                con.execute(f"ALTER TABLE nexus_tenants ADD COLUMN {column} {definition}")
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_nexus_tenants_stripe_subscription "
            "ON nexus_tenants(stripe_subscription_id)"
        )


def tenant_db_path(owner_db_path: str, tenant_id: str) -> str:
    # UUID validation prevents a tenant identifier from escaping the tenant directory.
    safe_id = str(uuid.UUID(tenant_id))
    configured = os.getenv("NEXUS_TENANT_DB_DIR")
    root = Path(configured) if configured else Path(owner_db_path).resolve().parent / "tenants"
    root.mkdir(parents=True, exist_ok=True)
    return str(root / f"{safe_id}.db")


def create_tenant(owner_db_path: str, name: str) -> dict[str, Any]:
    clean_name = name.strip()
    if not 2 <= len(clean_name) <= 120:
        raise ValueError("Tenant name must be between 2 and 120 characters.")
    init_tenant_registry(owner_db_path)
    tenant_id = str(uuid.uuid4())
    token = secrets.token_urlsafe(48)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    created_at = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(owner_db_path) as con:
        con.execute(
            """INSERT INTO nexus_tenants
               (id,name,token_hash,created_at,active,plan,subscription_status,monthly_task_limit)
               VALUES(?,?,?,?,1,'pilot','manual',25)""",
            (tenant_id, clean_name, token_hash, created_at),
        )
    return {
        "id": tenant_id,
        "name": clean_name,
        "api_token": token,
        "created_at": created_at,
        "active": True,
    }


def get_tenant_for_token(owner_db_path: str, token: str) -> dict[str, Any] | None:
    init_tenant_registry(owner_db_path)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with sqlite3.connect(owner_db_path) as con:
        con.row_factory = sqlite3.Row
        row = con.execute(
            "SELECT id,name,created_at,active,plan,subscription_status,monthly_task_limit,stripe_customer_id,stripe_subscription_id,billing_period_end,paypal_subscription_id,payment_provider FROM nexus_tenants WHERE token_hash=? AND active=1",
            (token_hash,),
        ).fetchone()
    return dict(row) if row else None


def list_tenants(owner_db_path: str) -> list[dict[str, Any]]:
    init_tenant_registry(owner_db_path)
    with sqlite3.connect(owner_db_path) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute(
            "SELECT id,name,created_at,active,plan,subscription_status,monthly_task_limit,billing_period_end,paypal_subscription_id,payment_provider FROM nexus_tenants ORDER BY created_at DESC"
        ).fetchall()
    return [{**dict(row), "active": bool(row["active"])} for row in rows]


def revoke_tenant(owner_db_path: str, tenant_id: str) -> bool:
    init_tenant_registry(owner_db_path)
    with sqlite3.connect(owner_db_path) as con:
        cur = con.execute(
            "UPDATE nexus_tenants SET active=0 WHERE id=? AND active=1",
            (str(uuid.UUID(tenant_id)),),
        )
    return cur.rowcount == 1


def active_tenant_ids(owner_db_path: str) -> list[str]:
    init_tenant_registry(owner_db_path)
    with sqlite3.connect(owner_db_path) as con:
        rows = con.execute(
            "SELECT id FROM nexus_tenants WHERE active=1 ORDER BY created_at"
        ).fetchall()
    return [row[0] for row in rows]


def rotate_tenant_token(owner_db_path: str, tenant_id: str) -> str | None:
    """Replace an active tenant API token and return the new secret once."""
    safe_id = str(uuid.UUID(tenant_id))
    new_token = secrets.token_urlsafe(48)
    token_hash = hashlib.sha256(new_token.encode("utf-8")).hexdigest()
    init_tenant_registry(owner_db_path)
    with sqlite3.connect(owner_db_path) as con:
        cur = con.execute(
            "UPDATE nexus_tenants SET token_hash=? WHERE id=? AND active=1",
            (token_hash, safe_id),
        )
    return new_token if cur.rowcount == 1 else None


def get_tenant_by_id(owner_db_path: str, tenant_id: str) -> dict[str, Any] | None:
    init_tenant_registry(owner_db_path)
    with sqlite3.connect(owner_db_path) as con:
        con.row_factory = sqlite3.Row
        row = con.execute(
            """SELECT id,name,created_at,active,plan,subscription_status,
                      monthly_task_limit,stripe_customer_id,stripe_subscription_id,
                      billing_period_end
               FROM nexus_tenants WHERE id=?""",
            (str(uuid.UUID(tenant_id)),),
        ).fetchone()
    return {**dict(row), "active": bool(row["active"])} if row else None


def get_tenant_by_subscription(owner_db_path: str, subscription_id: str) -> dict[str, Any] | None:
    init_tenant_registry(owner_db_path)
    with sqlite3.connect(owner_db_path) as con:
        con.row_factory = sqlite3.Row
        row = con.execute(
            """SELECT id,name,plan,subscription_status,stripe_customer_id,
                      stripe_subscription_id,monthly_task_limit
               FROM nexus_tenants WHERE stripe_subscription_id=?""",
            (subscription_id,),
        ).fetchone()
    return dict(row) if row else None


def update_tenant_billing(
    owner_db_path: str, tenant_id: str, *, plan: str,
    subscription_status: str, monthly_task_limit: int,
    stripe_customer_id: str | None = None,
    stripe_subscription_id: str | None = None,
    billing_period_end: str | None = None,
) -> bool:
    init_tenant_registry(owner_db_path)
    with sqlite3.connect(owner_db_path) as con:
        cur = con.execute(
            """UPDATE nexus_tenants
               SET plan=?,subscription_status=?,monthly_task_limit=?,
                   stripe_customer_id=COALESCE(?,stripe_customer_id),
                   stripe_subscription_id=COALESCE(?,stripe_subscription_id),
                   billing_period_end=?
               WHERE id=? AND active=1""",
            (plan, subscription_status, monthly_task_limit, stripe_customer_id,
             stripe_subscription_id, billing_period_end, str(uuid.UUID(tenant_id))),
        )
    return cur.rowcount == 1
