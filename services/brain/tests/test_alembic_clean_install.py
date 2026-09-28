"""The Brain migration has one frozen canonical PostgreSQL root."""

from __future__ import annotations

import sys
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from typing import TypeGuard

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

_VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"
_BRAIN_ROOT = Path(__file__).resolve().parents[1]
_REVISION = "0001_brain_v1_canonical"
_DDL_DIGEST = "af348198a742e6526bc04f3aa302cce2c7c1e3332549b8c0d32d6944c4927ca1"


def _is_object_tuple(value: object) -> TypeGuard[tuple[object, ...]]:
    return isinstance(value, tuple)


def _require_string(value: object) -> str:
    assert isinstance(value, str)
    return value


def test_canonical_migration_is_the_only_root_and_head() -> None:
    assert [path.name for path in _VERSIONS.glob("*.py")] == [
        "0001_brain_v1_canonical.py",
    ]

    config = Config(str(_BRAIN_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(_BRAIN_ROOT / "migrations"))
    revisions = ScriptDirectory.from_config(config)
    canonical = revisions.get_revision(_REVISION)

    assert canonical is not None
    assert canonical.revision == _REVISION
    assert canonical.down_revision is None
    assert revisions.get_current_head() == _REVISION
    assert tuple(
        revision.revision for revision in revisions.iterate_revisions("heads", "base")
    ) == (_REVISION,)
    assert not hasattr(canonical.module, "downgrade")


def test_canonical_migration_freezes_the_complete_768_dimension_catalog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The revision embeds frozen SQL and matches both the artifact and live DDL."""
    current_builders = (
        "contextunity.brain.storage.postgres._schema_extensions",
        "contextunity.brain.storage.postgres._schema_ddl",
        "contextunity.brain.storage.postgres._schema_rls",
        "contextunity.brain.storage.postgres._schema_catalog_snapshot",
    )
    for module in current_builders:
        monkeypatch.delitem(sys.modules, module, raising=False)

    canonical = run_path(str(_VERSIONS / "0001_brain_v1_canonical.py"))
    frozen_sql = canonical["_FROZEN_CATALOG_SQL"]
    assert _is_object_tuple(frozen_sql)
    statements = tuple(_require_string(statement) for statement in frozen_sql)
    assert canonical["revision"] == _REVISION
    assert canonical["down_revision"] is None
    assert canonical["_FROZEN_VECTOR_DIMENSION"] == 768
    assert isinstance(statements, tuple)
    assert len(statements) == 413
    assert all(isinstance(statement, str) for statement in statements)
    assert not any(module in sys.modules for module in current_builders)

    digest = sha256()
    for statement in statements:
        digest.update(statement.encode())
        digest.update(b"\0")
    assert digest.hexdigest() == _DDL_DIGEST

    from contextunity.brain.storage.postgres._schema_v1_catalog_artifact import CATALOG_ARTIFACT
    from contextunity.brain.storage.postgres.schema import (
        build_extension_sql,
        build_rls_sql,
        build_schema_sql,
    )

    assert CATALOG_ARTIFACT.ddl_digest == digest.hexdigest()
    current_sql = (*build_extension_sql(), *build_schema_sql(vector_dim=768), *build_rls_sql())
    assert statements == current_sql

    source = (_VERSIONS / "0001_brain_v1_canonical.py").read_text()
    assert "_v1_baseline_sql" not in source
    assert "build_extension_sql" not in source
    assert "build_schema_sql" not in source
    assert "build_rls_sql" not in source
