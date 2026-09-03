"""Shared public setup for Code Map review regressions."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Literal, Protocol

import pytest
from contextunity.core.types import JsonDict

from contextunity.forge.config import ForgeConfig
from contextunity.forge.workspace import code_map_query, runtime, service, worktree_service
from contextunity.forge.workspace.code_map_operations import CodeMapProfile, DoctorMode
from contextunity.forge.workspace.worktree_contracts import LocalWorkspace

from .canonical_git import CanonicalGit


class PublicCodeMapService:
    """Exact public service surface exercised by Code Map review tests."""

    current_workspace = staticmethod(service.current_workspace)
    code_map_inspect = staticmethod(service.code_map_inspect)
    code_map_query = staticmethod(service.code_map_query)
    worktree = staticmethod(service.worktree)


class CodeMapQueryExecutor(Protocol):
    """Typed operation callback accepted by the public Code Map query boundary."""

    def __call__(
        self,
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
    ) -> JsonDict: ...


def prepare_public_service(root: Path, monkeypatch: pytest.MonkeyPatch) -> PublicCodeMapService:
    """Bind one temporary workspace to the public Code Map service seam."""
    CanonicalGit.bind(root, monkeypatch)
    config = ForgeConfig(
        monorepo_root=str(root),
        workspace_root=str(root.parent),
        local_evidence_cache_root=str(root.parent / ".cache"),
        mcp_runtime_dir=str(root.parent / "runtime"),
    )
    monkeypatch.setattr(service, "get_config", lambda: config)
    monkeypatch.setattr(runtime, "get_config", lambda: config)
    monkeypatch.setattr(worktree_service, "get_config", lambda: config)
    return PublicCodeMapService()


def build_code_map(service_module: PublicCodeMapService) -> Path:
    """Build the current temporary workspace Code Map and return its database path."""
    workspace = service_module.current_workspace()
    database = workspace.cache_dir / "code-map.sqlite"
    code_map_query.index_builder.build(workspace.root, database, force=True)
    return database
