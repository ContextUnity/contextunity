"""Failure aggregation contract for the canonical disposable-database helper."""

from __future__ import annotations

import pytest
from sqlalchemy.engine import make_url

from tests.integration.brain.postgres import support

pytestmark = [pytest.mark.integration, pytest.mark.integration_live, pytest.mark.asyncio]


class _FailingDatabaseAdmin:
    def __init__(self) -> None:
        self.commands: list[str] = []

    async def execute(self, statement: object) -> None:
        rendered = str(statement)
        if "CREATE DATABASE" in rendered:
            self.commands.append("create")
        elif "DROP DATABASE" in rendered:
            self.commands.append("drop")
            raise RuntimeError("drop failed")

    async def close(self) -> None:
        self.commands.append("close")
        raise RuntimeError("close failed")


async def test_disposable_postgres_database_groups_body_and_cleanup_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The canonical lifecycle attempts drop and close after a body failure."""
    admin = _FailingDatabaseAdmin()

    async def _connect(_: str, *, autocommit: bool) -> _FailingDatabaseAdmin:
        assert autocommit is True
        return admin

    monkeypatch.setattr(support.AsyncConnection, "connect", _connect)

    with pytest.raises(BaseExceptionGroup) as raised:
        async with support.disposable_postgres_database("postgresql://fixture", "fixture"):
            raise RuntimeError("body failed")

    assert admin.commands == ["create", "drop", "close"]
    assert [str(error) for error in raised.value.exceptions] == ["body failed", "drop failed", "close failed"]


class _DatabaseAdmin:
    async def execute(self, _: object) -> None:
        pass

    async def close(self) -> None:
        pass


async def test_disposable_postgres_database_replaces_only_url_database_component(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The URL renderer retains all non-database connection fields."""
    admin = _DatabaseAdmin()
    admin_dsn = (
        "postgresql://brain:secret@example.test:5433/postgres?sslmode=require&options=-c%20statement_timeout%3D1"
    )

    async def connect(_: str, *, autocommit: bool) -> _DatabaseAdmin:
        assert autocommit is True
        return admin

    monkeypatch.setattr(support.AsyncConnection, "connect", connect)

    async with support.disposable_postgres_database(admin_dsn, "fixture") as database_dsn:
        url = make_url(database_dsn)

    assert url.drivername == "postgresql"
    assert url.username == "brain"
    assert url.password == "secret"
    assert url.host == "example.test"
    assert url.port == 5433
    assert url.database == "fixture"
    assert url.query == {"sslmode": "require", "options": "-c statement_timeout=1"}


@pytest.mark.parametrize(
    "admin_dsn",
    (
        "host=example.test user=brain password=secret dbname=postgres",
        "not a PostgreSQL URL",
    ),
)
async def test_disposable_postgres_database_rejects_non_url_dsn_before_creation(
    monkeypatch: pytest.MonkeyPatch,
    admin_dsn: str,
) -> None:
    """The helper rejects unsupported DSNs without opening an admin connection."""

    async def connect(_: str, *, autocommit: bool) -> _DatabaseAdmin:
        pytest.fail("DSN validation must precede database creation")

    monkeypatch.setattr(support.AsyncConnection, "connect", connect)

    with pytest.raises(ValueError, match="requires a SQLAlchemy PostgreSQL URL"):
        async with support.disposable_postgres_database(admin_dsn, "fixture"):
            pytest.fail("invalid DSNs must not yield")
