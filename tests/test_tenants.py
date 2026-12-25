import sqlite3

import pytest

from app.tenants import (
    create_tenant,
    get_tenant_for_token,
    init_tenant_registry,
    list_tenants,
    revoke_tenant,
    tenant_db_path,
)


def test_tenant_tokens_are_hashed_and_revocable(tmp_path):
    owner_db = str(tmp_path / "owner.db")
    init_tenant_registry(owner_db)
    tenant = create_tenant(owner_db, "Acme Robotics")
    assert get_tenant_for_token(owner_db, tenant["api_token"])["id"] == tenant["id"]

    with sqlite3.connect(owner_db) as con:
        stored_hash = con.execute(
            "SELECT token_hash FROM nexus_tenants WHERE id=?", (tenant["id"],)
        ).fetchone()[0]
    assert stored_hash != tenant["api_token"]
    assert len(stored_hash) == 64

    public_rows = list_tenants(owner_db)
    assert public_rows[0]["id"] == tenant["id"]
    assert "token_hash" not in public_rows[0]
    assert revoke_tenant(owner_db, tenant["id"])
    assert get_tenant_for_token(owner_db, tenant["api_token"]) is None


def test_tenant_database_path_rejects_non_uuid_ids(tmp_path):
    with pytest.raises(ValueError):
        tenant_db_path(str(tmp_path / "owner.db"), "../../outside")


def test_tenant_token_rotation_invalidates_old_secret(tmp_path):
    from app.tenants import rotate_tenant_token

    owner_db = str(tmp_path / "owner.db")
    tenant = create_tenant(owner_db, "Rotate Me")
    old_token = tenant["api_token"]
    new_token = rotate_tenant_token(owner_db, tenant["id"])
    assert new_token
    assert new_token != old_token
    assert get_tenant_for_token(owner_db, old_token) is None
    assert get_tenant_for_token(owner_db, new_token)["id"] == tenant["id"]
