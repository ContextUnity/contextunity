"""Lifecycle failure coverage for the migration-backed Postgres fixture."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from services.brain.tests import postgres_test_store


class _MigrationResult:
    def __init__(
        self,
        row: tuple[object, ...],
        *,
        rows: bool = False,
        state: _FixtureState | None = None,
        fetch_stage: str | None = None,
    ) -> None:
        self._row = row
        self._rows = rows
        self._state = state
        self._fetch_stage = fetch_stage

    async def fetchone(self) -> tuple[object, ...]:
        if self._state is not None and self._fetch_stage is not None:
            self._state.fail_if_requested(self._fetch_stage)
        return self._row

    async def fetchall(self) -> list[tuple[object, ...]]:
        return [self._row] if self._rows else []


class _FailingMigrationConnection:
    async def execute(self, statement: object, *_: object) -> _MigrationResult | None:
        rendered = str(statement)
        if "FROM pg_depend" in rendered:
            return _MigrationResult((False,))
        if "to_regclass" in rendered:
            return _MigrationResult(("public.alembic_version",))
        if "WITH ledger" in rendered:
            return _MigrationResult((True,))
        if "SELECT version_num" in rendered:
            return _MigrationResult(("0001_brain_v1_canonical",), rows=True)
        if "pg_advisory_unlock" in rendered:
            raise RuntimeError("unlock failed")
        return None

    async def close(self) -> None:
        raise RuntimeError("close failed")


class _CleanupStore:
    def __init__(self, **_: object) -> None:
        pass

    async def close(self) -> None:
        pass


class _FailingSchemaAndRoleCleanupConnection:
    def __init__(self) -> None:
        self.commands: list[str] = []

    async def execute(self, statement: object) -> None:
        rendered = str(statement)
        if "DROP SCHEMA" in rendered:
            self.commands.append("schema")
            raise RuntimeError("schema drop failed")
        if "DROP ROLE" in rendered:
            self.commands.append("role")
            raise RuntimeError("role drop failed")

    async def close(self) -> None:
        self.commands.append("close")


@dataclass
class _FixtureState:
    fail_after: str | None = None
    cleanup_failures: frozenset[str] = frozenset()
    role_exists: bool = False
    membership_granted: bool = False
    public_acl_revoked: bool = False
    schema_owner: str = "application"
    schema_acl: str = "canonical"
    manifest_owner: str = "application"
    manifest_acl: str = "canonical"
    opened_connections: list[str] = field(default_factory=list)
    close_attempted_connections: list[str] = field(default_factory=list)
    closed_connections: list[str] = field(default_factory=list)
    cleanup_actions: list[str] = field(default_factory=list)
    _failure_raised: bool = False

    @property
    def catalog(self) -> str:
        return repr(
            (
                self.public_acl_revoked,
                self.schema_owner,
                self.schema_acl,
                self.manifest_owner,
                self.manifest_acl,
            )
        )

    def fail_if_requested(self, stage: str) -> None:
        if self.fail_after == stage and not self._failure_raised:
            self._failure_raised = True
            raise RuntimeError(f"{stage} failed")

    def record_cleanup(self, action: str) -> None:
        self.cleanup_actions.append(action)
        if action in self.cleanup_failures:
            raise RuntimeError(f"{action} failed")

    def assert_restored(self, canonical_catalog: str) -> None:
        assert not self.role_exists
        assert not self.membership_granted
        assert not self.public_acl_revoked
        assert self.schema_owner == "application"
        assert self.schema_acl == "canonical"
        assert self.manifest_owner == "application"
        assert self.manifest_acl == "canonical"
        assert self.catalog == canonical_catalog
        assert sorted(self.close_attempted_connections) == sorted(self.opened_connections)
        assert sorted(self.closed_connections) == sorted(self.opened_connections)


class _StatefulFixtureConnection:
    def __init__(self, state: _FixtureState, kind: str) -> None:
        self._state = state
        self._kind = kind
        self._state.opened_connections.append(kind)

    async def execute(self, statement: object, *_: object) -> _MigrationResult | None:
        rendered = str(statement)
        if "jsonb_build_array" in rendered:
            self._state.fail_if_requested("canonical_catalog_read")
            return _MigrationResult((self._state.catalog,))
        if "SELECT EXISTS" in rendered:
            self._state.fail_if_requested("role_existence_query")
            return _MigrationResult(
                (self._state.role_exists,),
                state=self._state,
                fetch_stage="role_existence_fetch",
            )
        if "NOT EXISTS (SELECT 1 FROM pg_roles" in rendered:
            return _MigrationResult(
                (not self._state.role_exists, not self._state.membership_granted)
            )
        if "FROM pg_roles AS roles" in rendered:
            self._state.fail_if_requested("restricted_schema_owner_bounds")
            return _MigrationResult((True,) * 16)

        if self._kind == "compensation":
            self._restore(rendered)
        else:
            self._provision(rendered)
        return None

    def _provision(self, rendered: str) -> None:
        if "SET LOCAL ROLE" in rendered:
            self._state.fail_if_requested("set_local_role")
        elif "SET LOCAL search_path" in rendered:
            self._state.fail_if_requested("set_local_search_path")
        elif "CREATE ROLE" in rendered:
            self._state.role_exists = True
            self._state.fail_if_requested("role_creation")
        elif "GRANT" in rendered:
            self._state.membership_granted = True
            self._state.fail_if_requested("membership_grant")
        elif "REVOKE ALL PRIVILEGES ON SCHEMA public" in rendered:
            self._state.public_acl_revoked = True
            self._state.fail_if_requested("public_acl_revoke")
        elif "ALTER SCHEMA" in rendered:
            self._state.schema_owner = "restricted"
            self._state.schema_acl = "restricted"
            self._state.fail_if_requested("schema_ownership")
        elif "ALTER TABLE" in rendered:
            self._state.manifest_owner = "restricted"
            self._state.manifest_acl = "restricted"
            self._state.fail_if_requested("manifest_ownership")

    def _restore(self, rendered: str) -> None:
        if "ALTER TABLE" in rendered:
            self._state.manifest_owner = "application"
            self._state.record_cleanup("restore_manifest_owner")
        elif "ALTER SCHEMA" in rendered:
            self._state.schema_owner = "application"
            self._state.record_cleanup("restore_schema_owner")
        elif "REASSIGN OWNED" in rendered:
            self._state.record_cleanup("reassign_owned")
        elif "DROP OWNED" in rendered:
            self._state.record_cleanup("drop_owned")
        elif "SCHEMA public" in rendered:
            self._state.public_acl_revoked = False
            self._state.record_cleanup("restore_public_acl")
        elif "REVOKE ALL PRIVILEGES ON SCHEMA" in rendered:
            self._state.schema_acl = "canonical"
            self._state.record_cleanup("restore_schema_acl")
        elif "REVOKE ALL PRIVILEGES ON TABLE" in rendered:
            self._state.manifest_acl = "canonical"
            self._state.record_cleanup("restore_manifest_acl")
        elif "REVOKE" in rendered:
            self._state.membership_granted = False
            self._state.record_cleanup("revoke_membership")
        elif "DROP ROLE" in rendered:
            self._state.role_exists = False
            self._state.record_cleanup("drop_role")

    async def rollback(self) -> None:
        self._state.record_cleanup("rollback")

    async def commit(self) -> None:
        pass

    async def close(self) -> None:
        self._state.close_attempted_connections.append(self._kind)
        stage = f"{self._kind}_connection_close"
        if self._kind in {"compensation", "restricted"}:
            self._state.record_cleanup(stage)
        else:
            self._state.fail_if_requested(stage)
        self._state.closed_connections.append(self._kind)


def _connect_fixture(state: _FixtureState):
    autocommit_connections = 0

    async def connect(_: str, *, autocommit: bool = False) -> _StatefulFixtureConnection:
        nonlocal autocommit_connections
        if autocommit:
            kind = "provision" if autocommit_connections == 0 else "compensation"
            autocommit_connections += 1
        else:
            state.fail_if_requested("restricted_connection_creation")
            kind = "restricted"
        return _StatefulFixtureConnection(state, kind)

    return connect


@pytest.mark.asyncio
async def test_apply_v1_baseline_groups_unlock_and_close_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Independent fixture-cleanup failures cannot be reported as success."""
    connection = _FailingMigrationConnection()

    async def connect(_: str, *, autocommit: bool) -> _FailingMigrationConnection:
        assert autocommit is True
        return connection

    def upgrade(_: object, __: str) -> None:
        raise RuntimeError("migration failed")

    monkeypatch.setattr(postgres_test_store.AsyncConnection, "connect", connect)
    monkeypatch.setattr(postgres_test_store.command, "upgrade", upgrade)

    with pytest.raises(BaseExceptionGroup) as raised:
        await postgres_test_store.apply_v1_baseline("postgresql://fixture", "brain")

    assert [str(error) for error in raised.value.exceptions] == [
        "migration failed",
        "unlock failed",
        "close failed",
    ]


@pytest.mark.asyncio
async def test_migrated_postgres_store_attempts_role_drop_after_schema_drop_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fixture cleanup preserves the body failure and every catalog cleanup failure."""
    admin = _FailingSchemaAndRoleCleanupConnection()

    async def apply_baseline(_: str, __: str) -> None:
        pass

    async def connect(_: str, *, autocommit: bool) -> _FailingSchemaAndRoleCleanupConnection:
        assert autocommit is True
        return admin

    monkeypatch.setattr(postgres_test_store, "PostgresBrainStore", _CleanupStore)
    monkeypatch.setattr(postgres_test_store, "apply_v1_baseline", apply_baseline)
    monkeypatch.setattr(postgres_test_store.AsyncConnection, "connect", connect)

    with pytest.raises(BaseExceptionGroup) as raised:
        async with postgres_test_store.migrated_postgres_store("postgresql://fixture", "brain"):
            raise RuntimeError("body failed")

    assert admin.commands == ["schema", "role", "close"]
    assert [str(error) for error in raised.value.exceptions] == [
        "body failed",
        "schema drop failed",
        "role drop failed",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stage", "expected_cleanup", "restores_mutable_effects"),
    (
        ("canonical_catalog_read", (), False),
        ("role_existence_query", (), False),
        ("role_existence_fetch", (), False),
        (
            "role_creation",
            (
                "reassign_owned",
                "drop_owned",
                "restore_schema_acl",
                "restore_manifest_acl",
                "drop_role",
            ),
            True,
        ),
        (
            "membership_grant",
            (
                "reassign_owned",
                "drop_owned",
                "restore_schema_acl",
                "restore_manifest_acl",
                "revoke_membership",
                "drop_role",
            ),
            True,
        ),
        (
            "public_acl_revoke",
            (
                "reassign_owned",
                "drop_owned",
                "restore_public_acl",
                "restore_schema_acl",
                "restore_manifest_acl",
                "revoke_membership",
                "drop_role",
            ),
            True,
        ),
        (
            "schema_ownership",
            (
                "restore_schema_owner",
                "reassign_owned",
                "drop_owned",
                "restore_public_acl",
                "restore_schema_acl",
                "restore_manifest_acl",
                "revoke_membership",
                "drop_role",
            ),
            True,
        ),
        (
            "manifest_ownership",
            (
                "restore_manifest_owner",
                "restore_schema_owner",
                "reassign_owned",
                "drop_owned",
                "restore_public_acl",
                "restore_schema_acl",
                "restore_manifest_acl",
                "revoke_membership",
                "drop_role",
            ),
            True,
        ),
        (
            "provision_connection_close",
            (
                "restore_manifest_owner",
                "restore_schema_owner",
                "reassign_owned",
                "drop_owned",
                "restore_public_acl",
                "restore_schema_acl",
                "restore_manifest_acl",
                "revoke_membership",
                "drop_role",
            ),
            True,
        ),
        (
            "restricted_connection_creation",
            (
                "restore_manifest_owner",
                "restore_schema_owner",
                "reassign_owned",
                "drop_owned",
                "restore_public_acl",
                "restore_schema_acl",
                "restore_manifest_acl",
                "revoke_membership",
                "drop_role",
            ),
            True,
        ),
        (
            "set_local_role",
            (
                "rollback",
                "restricted_connection_close",
                "restore_manifest_owner",
                "restore_schema_owner",
                "reassign_owned",
                "drop_owned",
                "restore_public_acl",
                "restore_schema_acl",
                "restore_manifest_acl",
                "revoke_membership",
                "drop_role",
            ),
            True,
        ),
        (
            "set_local_search_path",
            (
                "rollback",
                "restricted_connection_close",
                "restore_manifest_owner",
                "restore_schema_owner",
                "reassign_owned",
                "drop_owned",
                "restore_public_acl",
                "restore_schema_acl",
                "restore_manifest_acl",
                "revoke_membership",
                "drop_role",
            ),
            True,
        ),
        (
            "restricted_schema_owner_bounds",
            (
                "rollback",
                "restricted_connection_close",
                "restore_manifest_owner",
                "restore_schema_owner",
                "reassign_owned",
                "drop_owned",
                "restore_public_acl",
                "restore_schema_acl",
                "restore_manifest_acl",
                "revoke_membership",
                "drop_role",
            ),
            True,
        ),
    ),
)
async def test_restricted_fixture_compensates_each_provisioning_failure(
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
    expected_cleanup: tuple[str, ...],
    restores_mutable_effects: bool,
) -> None:
    """One lifecycle owner restores every observable after each acquisition failure."""
    state = _FixtureState(fail_after=stage)
    canonical_catalog = state.catalog
    monkeypatch.setattr(postgres_test_store.AsyncConnection, "connect", _connect_fixture(state))

    with pytest.raises(RuntimeError, match=f"{stage} failed"):
        async with postgres_test_store.restricted_schema_owner_connection(
            "postgresql://fixture", "brain"
        ):
            pytest.fail("fixture acquisition must fail before yielding")

    if restores_mutable_effects:
        assert state.cleanup_actions == [*expected_cleanup, "compensation_connection_close"]
        if stage == "provision_connection_close":
            assert state.close_attempted_connections.count("provision") == 1
            assert "provision" not in state.closed_connections
            assert state.closed_connections == ["compensation"]
        else:
            state.assert_restored(canonical_catalog)
    else:
        assert state.cleanup_actions == []
        assert state.opened_connections == ["provision"]
        assert state.close_attempted_connections == ["provision"]
        assert state.closed_connections == ["provision"]
        assert not state.role_exists
        assert not state.membership_granted
        assert state.catalog == canonical_catalog


@pytest.mark.asyncio
async def test_restricted_fixture_preserves_primary_and_all_cleanup_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One lifecycle owner reports the primary failure before every cleanup failure."""
    state = _FixtureState(
        cleanup_failures=frozenset(
            {
                "rollback",
                "restricted_connection_close",
                "restore_manifest_owner",
                "restore_schema_owner",
                "compensation_connection_close",
            }
        )
    )
    canonical_catalog = state.catalog
    monkeypatch.setattr(postgres_test_store.AsyncConnection, "connect", _connect_fixture(state))

    with pytest.raises(BaseExceptionGroup) as raised:
        async with postgres_test_store.restricted_schema_owner_connection(
            "postgresql://fixture", "brain"
        ):
            raise RuntimeError("body failed")

    assert [str(error) for error in raised.value.exceptions] == [
        "body failed",
        "rollback failed",
        "restricted_connection_close failed",
        "restore_manifest_owner failed",
        "restore_schema_owner failed",
        "compensation_connection_close failed",
    ]
    assert state.catalog == canonical_catalog
    assert state.close_attempted_connections == ["provision", "restricted", "compensation"]
    assert state.closed_connections == ["provision"]
    assert state.close_attempted_connections.count("restricted") == 1
    assert state.close_attempted_connections.count("compensation") == 1
