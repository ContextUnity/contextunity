from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pytest
from contextunity.core.types import JsonDict
from support.code_map_current_query_bounds import (
    prepare_current_query_workspace,
    verified_query_enqueue,
)
from support.code_map_logical_relations import write_test_file

from contextunity.forge.workspace import code_map_currentness
from contextunity.forge.workspace import code_map_query as query_runtime
from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map_currentness import EnqueueResult
from contextunity.forge.workspace.contracts import CodeMapQueryResponse
from contextunity.forge.workspace.identity import LocalWorkspace

SchemaMutation = Literal["edge_relations_view", "nodes_name_index"]


def no_enqueue(
    workspace: LocalWorkspace, *, force: bool, bypass_debounce: bool = False
) -> EnqueueResult:
    pytest.fail(f"unexpected refresh enqueue: {workspace.workspace_id}, {force}, {bypass_debounce}")


def no_active_generation(_workspace: LocalWorkspace) -> None:
    return None


def refresh_unavailable(
    workspace: LocalWorkspace, *, force: bool, bypass_debounce: bool = False
) -> EnqueueResult:
    raise RuntimeError(f"refresh unavailable: {workspace.workspace_id}, {force}, {bypass_debounce}")


def forge_schema(connection: sqlite3.Connection, mutation: SchemaMutation) -> None:
    match mutation:
        case "edge_relations_view":
            connection.execute("DROP VIEW edge_relations")
            connection.execute(
                "CREATE VIEW edge_relations AS "
                "SELECT edges.id, src.id AS src, dst.id AS dst, edges.kind, edges.path, "
                "edges.line, edges.evidence, edges.confidence, edges.occurrence_count "
                "FROM edges JOIN nodes AS src ON src.node_id = edges.src_node_id "
                "JOIN nodes AS dst ON dst.node_id = edges.dst_node_id WHERE 1 = 0"
            )
        case "nodes_name_index":
            connection.execute("DROP INDEX nodes_name")
            connection.execute("CREATE INDEX nodes_name ON nodes(qualname)")


def query_overview(
    workspace: LocalWorkspace,
    *,
    refresh: Literal["auto", "never"] = "never",
    enqueue_refresh: code_map_currentness.EnqueueCodeMapRefresh = no_enqueue,
) -> CodeMapQueryResponse:
    return query_runtime.query_code_map(
        workspace,
        operation="overview",
        selector=None,
        selector_to=None,
        depth=None,
        limit=10,
        direction=None,
        view=None,
        profile=None,
        with_rationale=None,
        refresh=refresh,
        enqueue_refresh=enqueue_refresh,
    )


@pytest.mark.parametrize(
    ("operation", "selector", "depth", "profile"),
    [
        ("overview", None, None, None),
        ("explain", "function:target", 1, "runtime"),
    ],
)
def test_current_query_reuses_preflight_generation_without_rechecking_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    operation: Literal["overview", "explain"],
    selector: str | None,
    depth: int | None,
    profile: Literal["runtime"] | None,
) -> None:
    """Current queries retain their preflight certificate until the final source fence."""
    from contextunity.forge.workspace import code_map_verification

    workspace = prepare_current_query_workspace(tmp_path)
    certificate = asyncio.run(code_map_verification.verify(workspace))
    original_source_revision = code_map_currentness.source_revision
    source_revision_calls = 0

    def counted_source_revision(
        root: Path, database: Path, *, check: Callable[[], None] | None = None
    ) -> tuple[str, str]:
        nonlocal source_revision_calls
        source_revision_calls += 1
        return original_source_revision(root, database, check=check)

    def unexpected_currentness(_workspace: LocalWorkspace, _database: Path) -> bool:
        raise AssertionError("preflight already verified the current generation")

    monkeypatch.setattr(code_map_currentness, "source_revision", counted_source_revision)
    monkeypatch.setattr(code_map_currentness, "index_current", unexpected_currentness)
    token = code_map_verification.activate(certificate)
    try:
        response = query_runtime.query_code_map(
            workspace,
            operation=operation,
            selector=selector,
            selector_to=None,
            depth=depth,
            limit=10,
            direction=None,
            view=None,
            profile=profile,
            with_rationale=None,
            refresh="auto",
            enqueue_refresh=verified_query_enqueue,
        )
    finally:
        code_map_verification.deactivate(token)

    assert response.index_state == "current"
    assert response.result_available is True
    assert source_revision_calls == 2


def test_pre_v5_database_is_rejected_before_query_sql(tmp_path: Path) -> None:
    write_test_file(tmp_path, "services/demo/worker.py", "def target() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE metadata SET value = '4' WHERE key = 'schema_version'")
        connection.commit()

    _, state, diagnostic = code_map_currentness.stale_index_diagnostic(
        LocalWorkspace(tmp_path, tmp_path, database.parent, "pre-v5-diagnostic"),
        database,
        request=code_map_currentness.QueryRequest(),
    )

    assert state == "invalid", "pre-v5 database was exposed as queryable stale evidence"
    assert diagnostic["result_available"] is False
    assert diagnostic["reason"] == "incompatible_schema"


@pytest.mark.parametrize("mutation", ["edge_relations_view", "nodes_name_index"])
def test_metadata_matching_forged_schema_is_not_current_or_queryable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: SchemaMutation,
) -> None:
    write_test_file(tmp_path, "services/demo/worker.py", "def target() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        forge_schema(connection, mutation)
        connection.commit()
        assert connection.execute(
            "SELECT value FROM metadata WHERE key = 'schema_version'"
        ).fetchone()

    workspace = LocalWorkspace(tmp_path, tmp_path, database.parent, "forged-current-query")
    assert index_builder.is_current(tmp_path, database) is False
    graph_query_calls = 0

    def query_must_not_run(*_args: object, **_kwargs: object) -> JsonDict:
        nonlocal graph_query_calls
        graph_query_calls += 1
        pytest.fail("incompatible schema must not execute a graph query")

    monkeypatch.setattr(query_runtime, "execute_query", query_must_not_run)

    response = query_overview(workspace)

    assert graph_query_calls == 0
    assert response.index_state == "invalid"
    assert response.result_available is False
    assert response.result["refresh_required"] is True


@pytest.mark.parametrize("mutation", ["edge_relations_view", "nodes_name_index"])
def test_direct_query_rejects_schema_forged_after_initial_currentness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: SchemaMutation,
) -> None:
    """Fail closed when Code Map DDL changes after freshness but before query execution."""
    write_test_file(tmp_path, "services/demo/worker.py", "def target() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    workspace = LocalWorkspace(tmp_path, tmp_path, database.parent, "direct-query-toctou")
    monkeypatch.setattr(
        query_runtime.code_map_verification, "active_generation", no_active_generation
    )
    real_index_current = code_map_currentness.index_current
    currentness_checks = 0
    graph_query_calls = 0

    def forge_schema_after_initial_currentness(
        checked_workspace: LocalWorkspace, checked_database: Path
    ) -> bool:
        nonlocal currentness_checks
        currentness_checks += 1
        is_current = real_index_current(checked_workspace, checked_database)
        if currentness_checks == 1:
            assert is_current is True
            with sqlite3.connect(checked_database) as connection:
                forge_schema(connection, mutation)
                connection.commit()
                assert connection.execute(
                    "SELECT value FROM metadata WHERE key = 'schema_version'"
                ).fetchone()
        return is_current

    monkeypatch.setattr(
        code_map_currentness,
        "index_current",
        forge_schema_after_initial_currentness,
    )

    def query_must_not_run(*_args: object, **_kwargs: object) -> JsonDict:
        nonlocal graph_query_calls
        graph_query_calls += 1
        return {}

    monkeypatch.setattr(query_runtime, "execute_query", query_must_not_run)

    response = query_overview(
        workspace,
        refresh="auto",
        enqueue_refresh=refresh_unavailable,
    )

    assert currentness_checks == 1
    assert graph_query_calls == 0
    assert response.index_state == "invalid"
    assert response.result_available is False
    assert response.result == {
        "status": "stale",
        "database_state": "invalid",
        "refresh_required": True,
    }
