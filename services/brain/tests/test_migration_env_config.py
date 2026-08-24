"""Alembic migration database configuration regressions."""

from __future__ import annotations

import importlib.util
import sys
from contextlib import nullcontext
from pathlib import Path
from types import ModuleType
from uuid import uuid4

import pytest

MIGRATION_ENV = Path(__file__).parents[1] / "migrations" / "env.py"


class _MigrationConfig:
    config_file_name = None
    config_ini_section = "alembic"

    def get_main_option(self, option: str) -> str:
        del option
        return ""

    def get_section(self, section: str, default: dict[str, object]) -> dict[str, object]:
        del section
        return default


class _MigrationContext:
    config = _MigrationConfig()

    def is_offline_mode(self) -> bool:
        return True

    def configure(self, **kwargs: object) -> None:
        del kwargs

    def execute(self, statement: str) -> None:
        del statement

    def begin_transaction(self):
        return nullcontext()

    def run_migrations(self) -> None:
        pass


def _load_migration_env(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Load Alembic's production environment without executing a migration."""
    alembic = ModuleType("alembic")
    setattr(alembic, "context", _MigrationContext())
    monkeypatch.setitem(sys.modules, "alembic", alembic)

    module_name = f"brain_migration_env_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(module_name, MIGRATION_ENV)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, module_name, module)
    spec.loader.exec_module(module)
    return module


def test_migration_url_prefers_postgres_credential(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    credential_dir = tmp_path / "credentials"
    credential_dir.mkdir()
    (credential_dir / "postgres_dsn").write_text("postgresql://credential-dsn\n", encoding="utf-8")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(credential_dir))
    monkeypatch.setenv("POSTGRES_DSN", "postgresql://environment-dsn")

    migration_env = _load_migration_env(monkeypatch)

    assert migration_env._get_url() == "postgresql+psycopg://credential-dsn"


def test_migration_url_uses_postgres_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.setenv("POSTGRES_DSN", "postgres://environment-dsn")

    migration_env = _load_migration_env(monkeypatch)

    assert migration_env._get_url() == "postgresql+psycopg://environment-dsn"
