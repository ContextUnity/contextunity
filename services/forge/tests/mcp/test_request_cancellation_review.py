"""Code Map review regressions by bounded behavioral seam."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Literal

import pytest
from contextunity.core.types import JsonDict
from support.canonical_git import CanonicalGit
from support.code_map_review import CodeMapQueryExecutor, build_code_map, prepare_public_service

from contextunity.forge.workspace import worktree_service
from contextunity.forge.workspace.code_map_operations import CodeMapProfile, DoctorMode
from contextunity.forge.workspace.snapshot_reader import ManifestBinding
from contextunity.forge.workspace.worktree_contracts import LocalWorkspace, WorktreeDiffResponse
from contextunity.forge.workspace.worktree_discovery import DiscoveredWorkspace


@pytest.mark.asyncio
async def test_cancelled_offloaded_query_interrupts_only_its_connection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that abandons a cancelled MCP worker before SQLite cleanup."""
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    git = CanonicalGit.at(root)
    git.setup("add", ".")
    git.setup("commit")
    build_code_map(service)
    execute_query: CodeMapQueryExecutor = query_owner.execute_query
    started = threading.Event()

    def blocked_query(
        connection: sqlite3.Connection,
        workspace: LocalWorkspace,
        *,
        operation: str,
        selector: str | None,
        selector_to: str | None,
        depth: int,
        limit: int,
        direction: Literal["both", "in", "out"],
        view: Literal["full", "paths-only", "summary"],
        profile: CodeMapProfile,
        with_rationale: bool,
        query_text: str | None = None,
        match_mode: str = "all",
        component: str | None = None,
        path_prefix: str | None = None,
        source_class: str | None = None,
        cursor: str | None = None,
        analysis_sql: str | None = None,
        mode: DoctorMode = "summary",
        progress_handler: Callable[[], int] | None = None,
        progress_opcodes: int = 1_000,
        deadline_exceeded: Callable[[], bool] | None = None,
    ) -> JsonDict:
        if operation != "explain":
            return execute_query(
                connection,
                workspace,
                operation=operation,
                selector=selector,
                selector_to=selector_to,
                depth=depth,
                limit=limit,
                direction=direction,
                view=view,
                profile=profile,
                with_rationale=with_rationale,
                query_text=query_text,
                match_mode=match_mode,
                component=component,
                path_prefix=path_prefix,
                source_class=source_class,
                cursor=cursor,
                analysis_sql=analysis_sql,
                mode=mode,
                progress_handler=progress_handler,
                progress_opcodes=progress_opcodes,
                deadline_exceeded=deadline_exceeded,
            )
        started.set()
        connection.execute(
            "WITH RECURSIVE spin(value) AS (SELECT 1 UNION ALL "
            "SELECT value + 1 FROM spin WHERE value < 100000000) "
            "SELECT sum(value) FROM spin"
        ).fetchone()
        return execute_query(
            connection,
            workspace,
            operation=operation,
            selector=selector,
            selector_to=selector_to,
            depth=depth,
            limit=limit,
            direction=direction,
            view=view,
            profile=profile,
            with_rationale=with_rationale,
            query_text=query_text,
            match_mode=match_mode,
            component=component,
            path_prefix=path_prefix,
            source_class=source_class,
            cursor=cursor,
            analysis_sql=analysis_sql,
            mode=mode,
            progress_handler=progress_handler,
            progress_opcodes=progress_opcodes,
            deadline_exceeded=deadline_exceeded,
        )

    monkeypatch.setattr(query_owner, "execute_query", blocked_query)
    task = asyncio.create_task(
        query_owner.run_code_map_request(
            service.code_map_query,
            operation="explain",
            selector="function:target",
            depth=1,
            profile="runtime",
            refresh="never",
        )
    )
    try:
        assert await asyncio.to_thread(started.wait, 5)
        unrelated = await asyncio.wait_for(
            asyncio.to_thread(
                service.code_map_query,
                operation="inspect",
                selector="function:target",
                refresh="never",
            ),
            timeout=5,
        )
        assert unrelated.result_available is True
        unrelated_symbol = unrelated.result["symbol"]
        assert isinstance(unrelated_symbol, dict)
        assert unrelated_symbol["name"] == "target"
        task.cancel()
        with pytest.raises(LocalEvidenceQueryTimeoutError):
            await task

        result = service.code_map_query(
            operation="inspect",
            selector="function:target",
            refresh="never",
        )

        assert result.result_available is True
        symbol = result.result["symbol"]
        assert isinstance(symbol, dict)
        assert symbol["name"] == "target"
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_cancelled_snapshot_diff_releases_descriptor_resources_for_reuse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancelled public diff closes its descriptor reads before the next diff."""
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    build_code_map(service)
    base = service.current_workspace()
    other = replace(base)
    base_id, other_id = "0" * 24, "1" * 24
    records: tuple[DiscoveredWorkspace, ...] = (
        DiscoveredWorkspace(
            workspace_id=base_id,
            root=base.root,
            common_dir=base.common_dir or base.root,
            instance_token=base.instance_token,
            state="active",
            cache_dir=base.cache_dir,
        ),
        DiscoveredWorkspace(
            workspace_id=other_id,
            root=other.root,
            common_dir=other.common_dir or other.root,
            instance_token=other.instance_token,
            state="active",
            cache_dir=other.cache_dir,
        ),
    )
    workspaces: dict[str, LocalWorkspace] = {base_id: base, other_id: other}

    def load_workspace(_cache_root: Path, workspace_id: str) -> LocalWorkspace:
        return workspaces[workspace_id]

    from contextunity.forge.workspace import snapshot_compare
    from contextunity.forge.workspace.code_map_request import QueryRequest

    resource_admitted = threading.Event()
    cancellation_admitted = threading.Event()
    release_snapshot = threading.Event()
    open_database = snapshot_compare.open_read_only_database
    cancel_request = QueryRequest.cancel

    def open_after_admission(
        workspace: LocalWorkspace,
    ) -> tuple[int, int, sqlite3.Connection, ManifestBinding]:
        opened = open_database(workspace)
        if not resource_admitted.is_set():
            resource_admitted.set()
            assert release_snapshot.wait(timeout=5)
        return opened

    def record_cancellation(request: QueryRequest) -> None:
        cancel_request(request)
        cancellation_admitted.set()

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)
    monkeypatch.setattr(snapshot_compare, "open_read_only_database", open_after_admission)
    monkeypatch.setattr(QueryRequest, "cancel", record_cancellation)
    task = asyncio.create_task(
        query_owner.run_workspace_request(
            service.worktree,
            action="diff",
            workspace_id=base_id,
            other_workspace_id=other_id,
        )
    )
    try:
        assert await asyncio.to_thread(resource_admitted.wait, 5)
        task.cancel()
        assert await asyncio.to_thread(cancellation_admitted.wait, 5)
        release_snapshot.set()

        with pytest.raises(LocalEvidenceQueryTimeoutError):
            await task

        response = service.worktree(
            action="diff",
            workspace_id=base_id,
            other_workspace_id=other_id,
        )
        assert isinstance(response, WorktreeDiffResponse)
        assert response.files.changed_count == 0
    finally:
        release_snapshot.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
