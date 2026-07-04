"""Tests for SqliteSecretStore — persistent, Fernet-encrypted secret backend."""

from __future__ import annotations

import sqlite3

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.shield.secrets.sqlite_store import SqliteSecretStore
from cryptography.fernet import Fernet


@pytest.fixture
def master_key() -> str:
    return Fernet.generate_key().decode()


@pytest.fixture
def db_path(tmp_path) -> str:
    return str(tmp_path / "shield.db")


@pytest.fixture
def store(db_path, master_key) -> SqliteSecretStore:
    return SqliteSecretStore(db_path, master_key=master_key)


@pytest.mark.asyncio
async def test_put_get_round_trip(store):
    await store.put("prod/openai/api_key", "sk-secret", tenant_id="t1", created_by="tester")
    got = await store.get("prod/openai/api_key", tenant_id="t1")
    assert got is not None
    assert got.value == "sk-secret"
    assert got.version == 1
    assert got.tenant_id == "t1"
    assert got.encryption_backend == "fernet"


@pytest.mark.asyncio
async def test_value_is_encrypted_at_rest(store, db_path):
    await store.put("prod/db/password", "hunter2", tenant_id="t1")
    # Read the raw column directly — plaintext must NOT appear on disk.
    conn = sqlite3.connect(db_path)
    try:
        raw = conn.execute("SELECT value_encrypted FROM secrets WHERE path = ?", ("prod/db/password",)).fetchone()[0]
    finally:
        conn.close()
    assert "hunter2" not in raw
    assert raw.startswith("gAAAAA")  # Fernet magic prefix


@pytest.mark.asyncio
async def test_persists_across_instances(db_path, master_key):
    s1 = SqliteSecretStore(db_path, master_key=master_key)
    await s1.put("prod/x", "v1", tenant_id="t1")
    # A fresh store over the same file (simulating a restart) still sees it.
    s2 = SqliteSecretStore(db_path, master_key=master_key)
    got = await s2.get("prod/x", tenant_id="t1")
    assert got is not None and got.value == "v1"


@pytest.mark.asyncio
async def test_versioning_returns_latest(store):
    await store.put("prod/x", "v1", tenant_id="t1")
    meta2 = await store.put("prod/x", "v2", tenant_id="t1")
    assert meta2.version == 2
    latest = await store.get("prod/x", tenant_id="t1")
    assert latest.value == "v2" and latest.version == 2
    old = await store.get("prod/x", version=1, tenant_id="t1")
    assert old.value == "v1"


@pytest.mark.asyncio
async def test_list_latest_per_path_and_prefix(store):
    await store.put("prod/a", "1", tenant_id="t1")
    await store.put("prod/a", "2", tenant_id="t1")
    await store.put("staging/b", "3", tenant_id="t1")
    metas = await store.list("prod/", tenant_id="t1")
    paths = {m.path: m.version for m in metas}
    assert paths == {"prod/a": 2}  # only latest, only prefix match


@pytest.mark.asyncio
async def test_tenant_isolation(store):
    await store.put("shared/path", "t1-secret", tenant_id="t1")
    await store.put("shared/path", "t2-secret", tenant_id="t2")
    assert (await store.get("shared/path", tenant_id="t1")).value == "t1-secret"
    assert (await store.get("shared/path", tenant_id="t2")).value == "t2-secret"
    assert await store.get("shared/path", tenant_id="t3") is None


@pytest.mark.asyncio
async def test_rotate_invalidate_previous(store):
    await store.put("prod/key", "old", tenant_id="t1")
    old_v, new_v = await store.rotate("prod/key", "new", tenant_id="t1", invalidate_previous=True)
    assert (old_v, new_v) == (1, 2)
    assert (await store.get("prod/key", tenant_id="t1")).value == "new"
    # Old version soft-deleted → no longer retrievable.
    assert await store.get("prod/key", version=1, tenant_id="t1") is None


@pytest.mark.asyncio
async def test_delete_soft_deletes(store):
    await store.put("prod/gone", "bye", tenant_id="t1")
    assert await store.delete("prod/gone", tenant_id="t1") is True
    assert await store.get("prod/gone", tenant_id="t1") is None
    assert await store.delete("prod/never", tenant_id="t1") is False


@pytest.mark.asyncio
async def test_ttl_expiry(store, db_path):
    await store.put("prod/ephemeral", "temp", tenant_id="t1", ttl_seconds=3600)
    assert (await store.get("prod/ephemeral", tenant_id="t1")).value == "temp"

    conn = sqlite3.connect(db_path)
    try:
        _ = conn.execute(
            "UPDATE secrets SET expires_at = 1 WHERE path = ? AND tenant_id = ?",
            ("prod/ephemeral", "t1"),
        )
        conn.commit()
    finally:
        conn.close()

    assert await store.get("prod/ephemeral", tenant_id="t1") is None


@pytest.mark.asyncio
async def test_fail_closed_without_master_key(db_path):
    with pytest.raises(ConfigurationError, match="SHIELD_MASTER_KEY is required"):
        SqliteSecretStore(db_path, master_key="", dev_mode=False)


@pytest.mark.asyncio
async def test_dev_mode_plaintext(db_path):
    store = SqliteSecretStore(db_path, master_key="", dev_mode=True)
    meta = await store.put("dev/x", "plain", tenant_id="t1")
    assert meta.encryption_backend == "none"
    conn = sqlite3.connect(db_path)
    try:
        raw = conn.execute("SELECT value_encrypted FROM secrets WHERE path = ?", ("dev/x",)).fetchone()[0]
    finally:
        conn.close()
    assert raw == "plain"  # stored verbatim in dev mode
    assert (await store.get("dev/x", tenant_id="t1")).value == "plain"
