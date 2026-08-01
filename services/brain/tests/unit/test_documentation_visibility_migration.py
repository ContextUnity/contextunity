"""Bounded documentation visibility migration tests."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from contextunity.brain.storage.sqlite.schema import (
    apply_documentation_cell_kind_migration,
    apply_documentation_visibility_migration,
    ensure_cell_kind_guards,
    ensure_cell_visibility_guards,
    ensure_source_type_guards,
)


def _database() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    db.execute(
        """CREATE TABLE cells (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            source_type TEXT,
            visibility TEXT NOT NULL,
            content TEXT NOT NULL,
            metadata TEXT NOT NULL
        )"""
    )
    return db


def test_sqlite_documentation_visibility_migration_is_bounded_and_immutable() -> None:
    db = _database()
    rows = [
        ("target", "_doc", "documentation", "internal", "target", '{"kind":"doc"}'),
        ("legacy-manual", "_doc", "manual", "internal", "legacy", '{"kind":"doc"}'),
        ("test-doc", "_test", "documentation", "internal", "test", '{"sentinel":2}'),
        ("tenant-doc", "tenant-a", "documentation", "internal", "tenant", '{"sentinel":3}'),
    ]
    db.executemany("INSERT INTO cells VALUES (?, ?, ?, ?, ?, ?)", rows)
    sentinels_before = db.execute(
        "SELECT * FROM cells WHERE id NOT IN ('target', 'legacy-manual') ORDER BY id"
    ).fetchall()

    first = apply_documentation_visibility_migration(db)
    assert first == {"matched": 2, "updated": 2, "residual": 0, "out_of_scope_changed": 0}
    assert db.execute("SELECT visibility FROM cells WHERE id = 'target'").fetchone()[0] == "tenant"
    assert (
        db.execute("SELECT visibility FROM cells WHERE id = 'legacy-manual'").fetchone()[0]
        == "tenant"
    )
    assert (
        db.execute(
            "SELECT * FROM cells WHERE id NOT IN ('target', 'legacy-manual') ORDER BY id"
        ).fetchall()
        == sentinels_before
    )

    stored_before = db.execute(
        "SELECT value FROM schema_meta WHERE key = ?",
        ("migration_0013_documentation_visibility",),
    ).fetchone()[0]
    second = apply_documentation_visibility_migration(db)
    stored_after = db.execute(
        "SELECT value FROM schema_meta WHERE key = ?",
        ("migration_0013_documentation_visibility",),
    ).fetchone()[0]
    assert second == json.loads(stored_before)
    assert stored_after == stored_before

    ensure_cell_visibility_guards(db)
    with pytest.raises(sqlite3.IntegrityError, match="invalid cell visibility"):
        db.execute(
            "INSERT INTO cells VALUES (?, ?, ?, ?, ?, ?)",
            ("bad", "_doc", "documentation", "internal", "bad", "{}"),
        )


def test_sqlite_documentation_cell_kind_migration_is_bounded_and_immutable() -> None:
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    db.execute(
        """CREATE TABLE cells (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            cell_kind TEXT NOT NULL,
            source_type TEXT,
            visibility TEXT NOT NULL,
            content TEXT NOT NULL
        )"""
    )
    db.executemany(
        "INSERT INTO cells VALUES (?, ?, ?, ?, ?, ?)",
        [
            ("legacy", "_doc", "document", "documentation", "tenant", "legacy"),
            ("public", "_doc", "documentation", "documentation", "public", "public"),
            ("sentinel", "_doc", "fact", "manual", "tenant", "sentinel"),
        ],
    )

    first = apply_documentation_cell_kind_migration(db)
    assert first == {"matched": 2, "updated": 2, "residual": 0, "out_of_scope_changed": 0}
    assert db.execute("SELECT cell_kind, visibility FROM cells WHERE id = 'legacy'").fetchone() == (
        "documentation",
        "tenant",
    )
    assert db.execute("SELECT visibility FROM cells WHERE id = 'public'").fetchone()[0] == "tenant"
    stored = db.execute(
        "SELECT value FROM schema_meta WHERE key = 'migration_0014_documentation_cell_kind'"
    ).fetchone()[0]
    assert apply_documentation_cell_kind_migration(db) == json.loads(stored)

    ensure_cell_kind_guards(db)
    with pytest.raises(sqlite3.IntegrityError, match="invalid cell kind"):
        db.execute(
            "INSERT INTO cells VALUES (?, ?, ?, ?, ?, ?)",
            ("bad", "_doc", "arbitrary", "documentation", "tenant", "bad"),
        )

    ensure_source_type_guards(db)
    with pytest.raises(sqlite3.IntegrityError, match="invalid cell source type"):
        db.execute(
            "INSERT INTO cells VALUES (?, ?, ?, ?, ?, ?)",
            ("bad-source", "_doc", "documentation", "", "tenant", "bad"),
        )


def test_sqlite_migration_rejects_malformed_existing_receipt() -> None:
    db = _database()
    db.execute(
        "INSERT INTO schema_meta VALUES (?, ?)",
        ("migration_0013_documentation_visibility", '{"matched": 1}'),
    )
    with pytest.raises(sqlite3.IntegrityError, match="invalid documentation visibility"):
        apply_documentation_visibility_migration(db)


class _Result:
    def __init__(self, values: list[object]) -> None:
        self._values = values

    def scalars(self) -> list[object]:
        return self._values

    def scalar_one(self) -> object:
        assert len(self._values) == 1
        return self._values[0]

    def mappings(self) -> _Result:
        return self

    def one_or_none(self) -> object | None:
        assert len(self._values) <= 1
        return self._values[0] if self._values else None


class _Bind:
    def __init__(self) -> None:
        self.cells = {
            "target": {
                "tenant_id": "_doc",
                "source_type": "documentation",
                "visibility": "internal",
            },
            "legacy-manual": {
                "tenant_id": "_doc",
                "source_type": "manual",
                "visibility": "internal",
            },
            "sentinel": {
                "tenant_id": "_test",
                "source_type": "documentation",
                "visibility": "internal",
            },
        }
        self.receipt: dict[str, object] | None = None

    def execute(self, statement: object, params: dict[str, object] | None = None) -> _Result:
        sql = str(statement)
        target_ids = [
            cell_id
            for cell_id, row in self.cells.items()
            if row["tenant_id"] == "_doc" and row["visibility"] == "internal"
        ]
        if sql.startswith("SELECT matched, updated, residual, out_of_scope_changed"):
            if self.receipt is None:
                return _Result([])
            return _Result(
                [
                    {
                        key: self.receipt[key]
                        for key in ("matched", "updated", "residual", "out_of_scope_changed")
                    }
                ]
            )
        if sql.startswith("SELECT id FROM cells"):
            return _Result(target_ids)
        if sql.startswith("UPDATE cells"):
            for cell_id in target_ids:
                self.cells[cell_id]["visibility"] = "tenant"
            return _Result(target_ids)
        if sql.startswith("SELECT COUNT(*) FROM cells"):
            return _Result([len(target_ids)])
        if sql.startswith("INSERT INTO cell_visibility_migration_receipts"):
            if self.receipt is None:
                assert params is not None
                self.receipt = dict(params)
            return _Result([])
        raise AssertionError(f"unexpected SQL: {sql}")


class _Op:
    def __init__(self, bind: _Bind) -> None:
        self.bind = bind
        self.ddl: list[str] = []

    def get_bind(self) -> _Bind:
        return self.bind

    def execute(self, statement: str) -> None:
        self.ddl.append(statement)


def _postgres_migration_module() -> ModuleType:
    path = Path(__file__).parents[2] / "migrations/versions/0024_documentation_visibility.py"
    spec = importlib.util.spec_from_file_location("cu485_postgres_migration", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _set_migration_operation(module: ModuleType, operation: _Op) -> None:
    module.__dict__["op"] = operation


def _migration_operation(module: ModuleType, name: str) -> Callable[[], None]:
    candidate = module.__dict__.get(name)
    if not callable(candidate):
        raise AssertionError(f"migration module has no callable {name}")
    return candidate


def test_postgres_cell_kind_migration_repairs_only_canonical_doc_scope() -> None:
    from types import SimpleNamespace

    from sqlalchemy import create_engine, text

    path = Path(__file__).parents[2] / "migrations/versions/0025_documentation_cell_kind.py"
    spec = importlib.util.spec_from_file_location("cu485_postgres_cell_kind_migration", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE cells (id TEXT PRIMARY KEY, tenant_id TEXT, "
                "source_type TEXT, cell_kind TEXT, visibility TEXT)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO cells VALUES "
                "('legacy', '_doc', 'documentation', 'document', 'public'), "
                # Synthetic pre-migration _doc row: old generic producer label.
                "('legacy-wrong-source', '_doc', 'manual', 'document', 'tenant'), "
                "('nullable', '_doc', 'documentation', 'documentation', NULL), "
                "('doc-fact', '_doc', 'manual', 'fact', 'tenant'), "
                "('sentinel', '_test', 'documentation', 'document', 'public')"
            )
        )
        module.op = SimpleNamespace(get_bind=lambda: connection)
        module.upgrade()
        module.upgrade()
        rows = connection.execute(
            text("SELECT id, source_type, cell_kind, visibility FROM cells ORDER BY id")
        ).all()
        assert rows == [
            ("doc-fact", "manual", "fact", "tenant"),
            ("legacy", "documentation", "documentation", "tenant"),
            ("legacy-wrong-source", "documentation", "documentation", "tenant"),
            ("nullable", "documentation", "documentation", "tenant"),
            ("sentinel", "documentation", "document", "public"),
        ]


def test_postgres_migration_upgrade_and_downgrade_preserve_closed_contract() -> None:
    module = _postgres_migration_module()
    bind = _Bind()
    operation = _Op(bind)
    _set_migration_operation(module, operation)

    _migration_operation(module, "upgrade")()
    assert bind.cells["target"]["visibility"] == "tenant"
    assert bind.cells["legacy-manual"]["visibility"] == "tenant"
    assert bind.cells["sentinel"]["visibility"] == "internal"
    assert bind.receipt == {
        "migration_id": "0024_documentation_visibility",
        "matched": 2,
        "updated": 2,
        "residual": 0,
        "out_of_scope_changed": 0,
    }
    assert any(
        "CHECK (visibility IN ('private','tenant','public'))" in ddl for ddl in operation.ddl
    )

    first_receipt = dict(bind.receipt)
    _migration_operation(module, "upgrade")()
    assert bind.receipt == first_receipt

    operation.ddl.clear()
    _migration_operation(module, "downgrade")()
    assert operation.ddl
    assert all("'internal'" not in ddl for ddl in operation.ddl)


def test_postgres_migration_rejects_malformed_existing_receipt() -> None:
    module = _postgres_migration_module()
    bind = _Bind()
    bind.receipt = {
        "migration_id": "0024_documentation_visibility",
        "matched": 1,
        "updated": 0,
        "residual": 0,
        "out_of_scope_changed": 0,
    }
    _set_migration_operation(module, _Op(bind))

    with pytest.raises(RuntimeError, match="invalid documentation visibility migration receipt"):
        _migration_operation(module, "upgrade")()
