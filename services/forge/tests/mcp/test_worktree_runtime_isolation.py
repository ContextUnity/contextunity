"""Regressions for isolating worktree resolution from shared runtime resolvers."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from support.canonical_git import CanonicalGit

from contextunity.forge.config import ForgeConfig
from contextunity.forge.workspace import code_map_query, runtime, service, worktree_service
from contextunity.forge.workspace.identity import DiscoveredWorkspace, workspace_cache_parent
from contextunity.forge.workspace.worktree_contracts import LocalWorkspace, WorktreeListResponse


def _config(root: Path, cache_root: Path) -> ForgeConfig:
    return ForgeConfig(
        monorepo_root=str(root),
        workspace_root=str(root.parent),
        local_evidence_cache_root=str(cache_root),
    )


def _configure_public_service(
    root: Path, cache_root: Path, monkeypatch: pytest.MonkeyPatch
) -> ForgeConfig:
    CanonicalGit.bind(root, monkeypatch)
    config = _config(root, cache_root)
    monkeypatch.setattr(service, "get_config", lambda: config)
    monkeypatch.setattr(runtime, "get_config", lambda: config)
    monkeypatch.setattr(worktree_service, "get_config", lambda: config)
    return config


def _build_code_map() -> None:
    workspace = service.current_workspace()
    code_map_query.index_builder.build(
        workspace.root,
        workspace.cache_dir / "code-map.sqlite",
        force=True,
    )


def _no_worktrees(_current: LocalWorkspace, *, cache_root: Path) -> tuple[DiscoveredWorkspace, ...]:
    del cache_root
    return ()


def test_worktree_alternate_cache_does_not_contaminate_runtime_code_map_query(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A worktree call cannot rebind the resolver used by the next Code Map query."""
    root = tmp_path / "workspace"
    root.mkdir()
    primary = _configure_public_service(root, tmp_path / "primary-cache", monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build_code_map()
    runtime_get_config = runtime.get_config
    runtime_cache_root = runtime._cache_root
    alternate = _config(root, tmp_path / "alternate-cache")
    monkeypatch.setattr(worktree_service, "get_config", lambda: alternate)
    monkeypatch.setattr(worktree_service, "discover_workspaces", _no_worktrees)

    listed = worktree_service.worktree(action="list")
    result = service.code_map_query(operation="query", selector="target", refresh="never")

    assert isinstance(listed, WorktreeListResponse)
    assert listed.worktrees == []
    assert runtime.get_config is runtime_get_config
    assert runtime._cache_root is runtime_cache_root
    assert runtime.get_config() is primary
    assert runtime._cache_root() == Path(primary.workspace_cache_root)
    assert result.status == "stale"
    assert result.index_state == "stale"
    assert result.result_available is True


def test_explicit_worktree_resolvers_keep_concurrent_cache_roots_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Explicit resolver dependencies cannot cross-contaminate concurrent cache roots."""
    root = tmp_path / "workspace"
    root.mkdir()
    _configure_public_service(root, tmp_path / "primary-cache", monkeypatch)
    first = _config(root, tmp_path / "first-cache")
    second = _config(root, tmp_path / "second-cache")

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_workspace, second_workspace = executor.map(
            runtime.workspace_for_config, (first, second)
        )

    assert first_workspace.cache_dir.parent == workspace_cache_parent(
        Path(first.workspace_cache_root)
    )
    assert second_workspace.cache_dir.parent == workspace_cache_parent(
        Path(second.workspace_cache_root)
    )
    assert first_workspace.cache_dir != second_workspace.cache_dir
