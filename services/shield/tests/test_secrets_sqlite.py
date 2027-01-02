"""Tests for SqliteSecretStore — persistent, Fernet-encrypted secret backend."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from collections.abc import Awaitable, Callable
from contextlib import closing
from pathlib import Path

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.shield.db import ShieldDB
from contextunity.shield.exceptions import ShieldNotFoundError, ShieldValidationError
from contextunity.shield.secrets.factory import create_secret_backend
from contextunity.shield.secrets.models import SecretValue
from contextunity.shield.secrets.sqlite_store import SqliteSecretStore
from cryptography.fernet import Fernet
from sqlite_lock_probe import probe_write_lock


@pytest.fixture
def master_key() -> str:
    return Fernet.generate_key().decode()


@pytest.fixture
def db_path(tmp_path: Path) -> str:
    return str(tmp_path / "shield.db")


@pytest.fixture
def store(db_path: str, master_key: str) -> SqliteSecretStore:
    return SqliteSecretStore(db_path, master_key=master_key)


async def _loaded(store: SqliteSecretStore, path: str, *, tenant_id: str, version: int = 0) -> SecretValue:
    value = await store.get(path, version=version, tenant_id=tenant_id)
    assert value is not None
    return value


def _raw_stored_value(db_path: str, path: str) -> str:
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT value_encrypted FROM secrets WHERE path = ?",
            (path,),
        ).fetchone()
        assert row is not None
        return row[0]
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_put_get_round_trip(store: SqliteSecretStore) -> None:
    await store.put("prod/openai/api_key", "sk-secret", tenant_id="t1", created_by="tester")
    got = await store.get("prod/openai/api_key", tenant_id="t1")
    assert got is not None
    assert got.value == "sk-secret"
    assert got.version == 1
    assert got.tenant_id == "t1"
    assert got.encryption_backend == "fernet"


@pytest.mark.asyncio
@pytest.mark.parametrize("backend", ["sqlite", "env"])
async def test_supplied_actor_is_stored_but_not_logged(
    db_path: str, caplog: pytest.LogCaptureFixture, backend: str
) -> None:
    store = create_secret_backend(backend, db_path=db_path, dev_mode=True)
    with caplog.at_level(logging.DEBUG, logger="contextunity.shield"):
        meta = await store.put("prod/key", "first", tenant_id="t1", created_by="supplied-actor")
        await store.rotate("prod/key", "second", tenant_id="t1", created_by="supplied-actor")
    assert meta.created_by == "supplied-actor"
    assert "Stored secret 'prod/key' v1 (tenant=t1)" in caplog.messages
    assert "supplied-actor" not in caplog.text


@pytest.mark.asyncio
async def test_value_is_encrypted_at_rest(store: SqliteSecretStore, db_path: str) -> None:
    await store.put("prod/db/password", "hunter2", tenant_id="t1")
    raw = _raw_stored_value(db_path, "prod/db/password")
    assert "hunter2" not in raw
    assert raw.startswith("gAAAAA")  # Fernet magic prefix


@pytest.mark.asyncio
async def test_persists_across_instances(db_path: str, master_key: str) -> None:
    s1 = SqliteSecretStore(db_path, master_key=master_key)
    await s1.put("prod/x", "v1", tenant_id="t1")
    # A fresh store over the same file (simulating a restart) still sees it.
    s2 = SqliteSecretStore(db_path, master_key=master_key)
    got = await s2.get("prod/x", tenant_id="t1")
    assert got is not None and got.value == "v1"


@pytest.mark.asyncio
async def test_versioning_returns_latest(store: SqliteSecretStore) -> None:
    await store.put("prod/x", "v1", tenant_id="t1")
    meta2 = await store.put("prod/x", "v2", tenant_id="t1")
    assert meta2.version == 2
    latest = await _loaded(store, "prod/x", tenant_id="t1")
    assert latest.value == "v2" and latest.version == 2
    old = await _loaded(store, "prod/x", version=1, tenant_id="t1")
    assert old.value == "v1"


@pytest.mark.asyncio
async def test_list_latest_per_path_and_prefix(store: SqliteSecretStore) -> None:
    await store.put("prod/a", "1", tenant_id="t1")
    await store.put("prod/a", "2", tenant_id="t1")
    await store.put("prod/b", "4", tenant_id="t1")
    await store.put("staging/b", "3", tenant_id="t1")
    await store.put("staging/prod/c", "prefix inside the path", tenant_id="t1")
    await store.put("prod/other-tenant", "5", tenant_id="t2")
    await store.put("prod/deleted", "6", tenant_id="t1")
    assert await store.delete("prod/deleted", tenant_id="t1") is True
    metas = await store.list("prod/", tenant_id="t1")
    # Only latest, only live, only this tenant, only prefix match, in path order.
    assert [(m.path, m.version) for m in metas] == [("prod/a", 2), ("prod/b", 1)]


@pytest.mark.asyncio
@pytest.mark.parametrize(("path", "value"), [("", "value"), ("prod/key", "")], ids=["no-path", "no-value"])
async def test_put_rejects_empty_path_or_value(store: SqliteSecretStore, path: str, value: str) -> None:
    with pytest.raises(ShieldValidationError, match="non-empty path and value"):
        await store.put(path, value, tenant_id="t1")
    assert await store.list(tenant_id="t1") == []


@pytest.mark.asyncio
async def test_list_omits_expired_secret_metadata(store: SqliteSecretStore, db_path: str) -> None:
    await store.put("prod/active", "active", tenant_id="t1")
    await store.put("prod/expired", "old", tenant_id="t1")
    expired = await store.put("prod/expired", "expired", tenant_id="t1")

    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "UPDATE secrets SET expires_at = ? WHERE path = ? AND version = ? AND tenant_id = ?",
            (time.time() - 1, "prod/expired", expired.version, "t1"),
        )
        conn.commit()
    finally:
        conn.close()

    assert await store.get("prod/expired", tenant_id="t1") is None
    metas = await store.list("prod/", tenant_id="t1")
    assert {(meta.path, meta.version) for meta in metas} == {("prod/active", 1)}


@pytest.mark.asyncio
async def test_tenant_isolation(store: SqliteSecretStore) -> None:
    await store.put("shared/path", "t1-secret", tenant_id="t1")
    await store.put("shared/path", "t2-secret", tenant_id="t2")
    assert (await _loaded(store, "shared/path", tenant_id="t1")).value == "t1-secret"
    assert (await _loaded(store, "shared/path", tenant_id="t2")).value == "t2-secret"
    assert await store.get("shared/path", tenant_id="t3") is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("latest_expired", "versions"), [(False, (1, 2)), (True, (0, 3))], ids=["live-latest", "expired-latest"]
)
async def test_rotate_invalidate_previous(
    store: SqliteSecretStore, db_path: str, latest_expired: bool, versions: tuple[int, int]
) -> None:
    await store.put("prod/key", "old", tenant_id="t1")
    await store.put("prod/key", "other-tenant", tenant_id="t2")
    # The sibling has both lower and higher versions than the rotated path ever reaches.
    for version in range(1, 6):
        await store.put("prod/sibling", f"sibling-{version}", tenant_id="t1")
    with closing(sqlite3.connect(db_path)) as conn:
        if latest_expired:
            expired = await store.put("prod/key", "expired", tenant_id="t1")
            conn.execute(
                "UPDATE secrets SET expires_at = ? WHERE path = 'prod/key' AND tenant_id = 't1' AND version = ?",
                (time.time() - 1, expired.version),
            )
            conn.commit()

        assert await store.rotate("prod/key", "new", tenant_id="t1", invalidate_previous=True) == versions

        new_version = versions[1]
        latest = await _loaded(store, "prod/key", tenant_id="t1")
        assert (latest.value, latest.version) == ("new", new_version)
        # Every earlier version is soft-deleted → no longer retrievable.
        for version in range(1, new_version):
            assert await store.get("prod/key", version=version, tenant_id="t1") is None
        rows = conn.execute(
            "SELECT version, deleted_at IS NOT NULL FROM secrets "
            "WHERE path = 'prod/key' AND tenant_id = 't1' ORDER BY version"
        ).fetchall()
    assert rows == [(version, int(version < new_version)) for version in range(1, new_version + 1)]
    assert (await _loaded(store, "prod/key", tenant_id="t2")).value == "other-tenant"
    for version in range(1, 6):
        sibling = await _loaded(store, "prod/sibling", version=version, tenant_id="t1")
        assert sibling.value == f"sibling-{version}"


@pytest.mark.asyncio
async def test_rotate_after_soft_delete_advances_past_deleted_versions(store: SqliteSecretStore, db_path: str) -> None:
    await store.put("prod/key", "old", tenant_id="t1")
    assert await store.delete("prod/key", version=1, tenant_id="t1") is True
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("UPDATE secrets SET deleted_at = 1000.0")
        conn.commit()
        assert await store.rotate("prod/key", "new", tenant_id="t1", invalidate_previous=True) == (0, 2)
        # Rotation keeps the time at which the earlier version was deleted.
        rows = conn.execute("SELECT version, deleted_at FROM secrets ORDER BY version").fetchall()
    assert rows == [(1, 1000.0), (2, None)]
    assert (await _loaded(store, "prod/key", tenant_id="t1")).value == "new"


@pytest.mark.asyncio
async def test_rotate_rolls_back_new_version_when_invalidation_fails(store: SqliteSecretStore, db_path: str) -> None:
    await store.put("prod/key", "old", tenant_id="t1")
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            "CREATE TRIGGER fail_invalidation BEFORE UPDATE OF deleted_at ON secrets "
            "BEGIN SELECT RAISE(ABORT, 'injected invalidation failure'); END"
        )

    with pytest.raises(sqlite3.IntegrityError, match="injected invalidation failure"):
        await store.rotate("prod/key", "new", tenant_id="t1", invalidate_previous=True)

    with closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("SELECT version, deleted_at FROM secrets").fetchall() == [(1, None)]
    assert (await _loaded(store, "prod/key", tenant_id="t1")).value == "old"


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["put", "rotate"])
async def test_version_write_holds_the_write_lock_from_its_first_read(
    store: SqliteSecretStore, db_path: str, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    """No other writer can take the version a put or rotation has read as the latest."""
    await store.put("prod/key", "first", tenant_id="t1")
    locked: list[bool] = []

    def _connect() -> sqlite3.Connection:
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        return probe_write_lock(connection, db_path, locked)

    monkeypatch.setattr(store, "_connect", _connect)
    _ = await _OPERATIONS[operation](store)
    monkeypatch.undo()

    assert len(locked) == 3 and all(locked)
    assert (await _loaded(store, "prod/key", tenant_id="t1")).version == 2


@pytest.mark.asyncio
async def test_concurrent_writers_get_distinct_monotonic_versions(db_path: str, master_key: str) -> None:
    """Two writers only: SQLite serves lock waiters unfairly, so a longer queue could outlast the busy timeout."""
    stores = [SqliteSecretStore(db_path, master_key=master_key) for _ in range(2)]
    meta, (old, new) = await asyncio.gather(
        stores[0].put("prod/key", "put", tenant_id="t1"), stores[1].rotate("prod/key", "rotate", tenant_id="t1")
    )

    assert {meta.version, new} == {1, 2}
    assert old == new - 1


_OPERATIONS: dict[str, Callable[[SqliteSecretStore], Awaitable[object]]] = {
    "get": lambda store: store.get("prod/key", tenant_id="t1"),
    "put": lambda store: store.put("prod/key", "new", tenant_id="t1"),
    "list": lambda store: store.list(tenant_id="t1"),
    "rotate": lambda store: store.rotate("prod/key", "new", tenant_id="t1"),
    "delete": lambda store: store.delete("prod/key", tenant_id="t1"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", _OPERATIONS)
async def test_event_loop_runs_while_an_operation_waits_for_the_sqlite_lock(
    store: SqliteSecretStore, db_path: str, operation: str
) -> None:
    await store.put("prod/key", "old", tenant_id="t1")
    with closing(sqlite3.connect(db_path)) as writer:
        writer.execute("BEGIN EXCLUSIVE")
        pending = asyncio.ensure_future(_OPERATIONS[operation](store))
        for _ in range(10):
            await asyncio.sleep(0)
        # An operation on the loop thread would have held it until the lock wait failed.
        assert not pending.done()
        writer.rollback()
    assert await pending


@pytest.mark.asyncio
async def test_stored_tags_are_narrowed_and_corruption_is_reported(store: SqliteSecretStore, db_path: str) -> None:
    await store.put("prod/key", "value", tenant_id="t1", tags={"env": "prod"})
    assert (await _loaded(store, "prod/key", tenant_id="t1")).tags == {"env": "prod"}
    with closing(sqlite3.connect(db_path)) as conn:
        for stored, expected in (('{"env": "prod", "n": 1}', {"env": "prod"}), ("[1]", {})):
            conn.execute("UPDATE secrets SET tags = ?", (stored,))
            conn.commit()
            assert (await _loaded(store, "prod/key", tenant_id="t1")).tags == expected
        conn.execute("UPDATE secrets SET tags = '{broken'")
        conn.commit()
    with pytest.raises(ShieldValidationError, match="tags of secret 'prod/key'"):
        await store.get("prod/key", tenant_id="t1")


@pytest.mark.asyncio
async def test_delete_soft_deletes(store: SqliteSecretStore) -> None:
    await store.put("prod/gone", "bye", tenant_id="t1")
    for value in ("v2", "v3", "v4"):
        await store.put("prod/gone", value, tenant_id="t1")
    await store.put("prod/gone", "other-tenant", tenant_id="t2")
    await store.put("prod/sibling", "other-path", tenant_id="t1")
    assert await store.delete("prod/gone", version=1, tenant_id="t1") is True
    assert await store.delete("prod/gone", version=3, tenant_id="t1") is True
    assert await store.delete("prod/gone", version=3, tenant_id="t1") is False  # already deleted
    live = [await store.get("prod/gone", version=version, tenant_id="t1") for version in range(1, 5)]
    assert [secret and secret.value for secret in live] == [None, "v2", None, "v4"]
    # Without a version, every remaining live one goes.
    assert await store.delete("prod/gone", tenant_id="t1") is True
    assert await store.get("prod/gone", tenant_id="t1") is None
    assert await store.delete("prod/never", tenant_id="t1") is False
    assert (await _loaded(store, "prod/gone", tenant_id="t2")).value == "other-tenant"
    assert (await _loaded(store, "prod/sibling", tenant_id="t1")).value == "other-path"


@pytest.mark.asyncio
async def test_ttl_expiry(store: SqliteSecretStore) -> None:
    ttl_seconds = 1
    meta = await store.put("prod/ephemeral", "temp", tenant_id="t1", ttl_seconds=ttl_seconds)
    assert meta.expires_at is not None
    assert (await _loaded(store, "prod/ephemeral", tenant_id="t1")).value == "temp"
    # The store exposes no clock injection; poll its public read boundary with a
    # bounded timeout instead of modifying persisted state or sleeping a full TTL.
    async with asyncio.timeout(ttl_seconds + 0.25):
        while await store.get("prod/ephemeral", tenant_id="t1") is not None:
            await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_fail_closed_without_master_key(db_path: str) -> None:
    with pytest.raises(ConfigurationError, match="SHIELD_MASTER_KEY is required"):
        SqliteSecretStore(db_path, master_key="", dev_mode=False)


@pytest.mark.asyncio
async def test_dev_mode_plaintext(db_path: str) -> None:
    store = SqliteSecretStore(db_path, master_key="", dev_mode=True)
    meta = await store.put("dev/x", "plain", tenant_id="t1")
    assert meta.encryption_backend == "none"
    assert _raw_stored_value(db_path, "dev/x") == "plain"
    assert (await _loaded(store, "dev/x", tenant_id="t1")).value == "plain"


def _stored_hmac(db: ShieldDB) -> str | None:
    blobs = db.fetch_project_key_blobs("proj")
    assert blobs is not None
    return db.decrypt_hmac_secret_text(blobs[1])


@pytest.mark.parametrize(
    "secret",
    [
        pytest.param("", id="empty"),
        pytest.param("x", id="one-character"),
        pytest.param("Zk3vQ9xLr7TnB2wYc5HdM8sJf4GpA6e", id="31-characters"),
        pytest.param(" " * 40, id="whitespace"),
        pytest.param("a" * 64, id="repeated-character"),
        pytest.param("abcd" * 8, id="repeated-pattern"),
        pytest.param("abcdefgh" * 4, id="few-distinct-characters"),
        pytest.param("a" * 40 + "bcdefghijk", id="skewed-distribution"),
    ],
)
def test_reset_hmac_rejects_weak_secret_without_mutation(db_path: str, master_key: str, secret: str) -> None:
    db = ShieldDB(db_path, master_key=master_key)
    db.create_project("proj", hmac_secret="original")
    with pytest.raises(ShieldValidationError) as rejected:
        db.reset_hmac("proj", hmac_secret=secret)
    assert len(secret) <= 1 or secret not in str(rejected.value)
    assert _stored_hmac(db) == "original"


@pytest.mark.parametrize(
    "secret",
    [
        pytest.param("Zk3vQ9xLr7TnB2wYc5HdM8sJf4GpA6eU", id="32-characters"),
        pytest.param("9f86d081884c7d659a2feaa0c55ad015", id="128-bit-hex"),
        pytest.param(None, id="generated"),
    ],
)
def test_reset_hmac_persists_strong_or_generated_secret(db_path: str, master_key: str, secret: str | None) -> None:
    db = ShieldDB(db_path, master_key=master_key)
    db.create_project("proj", hmac_secret="original")
    stored = db.reset_hmac("proj", hmac_secret=secret)
    assert _stored_hmac(db) == stored
    assert stored == secret if secret else len(stored) >= 32


def test_reset_hmac_failure_rolls_back_and_closes_the_connection(
    db_path: str, master_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = ShieldDB(db_path, master_key=master_key)
    db.create_project("proj", hmac_secret="original")
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            "CREATE TRIGGER fail_reset AFTER UPDATE OF hmac_secret_encrypted ON project_keys "
            "BEGIN SELECT missing_function(); END"
        )
    opened: list[sqlite3.Connection] = []
    open_connection = db.open_connection

    def _recording_open() -> sqlite3.Connection:
        opened.append(open_connection())
        return opened[-1]

    with monkeypatch.context() as patch:
        patch.setattr(db, "open_connection", _recording_open)
        with pytest.raises(sqlite3.OperationalError, match="missing_function"):
            db.reset_hmac("proj")
        with pytest.raises(ShieldNotFoundError):
            db.reset_hmac("unknown")

    assert len(opened) == 2
    for conn in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            conn.execute("SELECT 1")
    assert _stored_hmac(db) == "original"
