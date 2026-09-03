from __future__ import annotations

import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest


def _disabled_secret_config() -> SimpleNamespace:
    return SimpleNamespace(
        shield=SimpleNamespace(enabled=False, url=""),
        redis=SimpleNamespace(enabled=False, url=""),
        security=SimpleNamespace(
            platform_secret="",
            project_secret="",
        ),
        forge=SimpleNamespace(
            mcp_port=50800,
            mcp_brain_port=50151,
            mcp_brain_read_deadline_ms=30_000,
            mcp_brain_runtime_dir=Path("/tmp/contextunity-test-mcp-runtime"),
            mcp_capacity_global=12,
            mcp_capacity_heavy=2,
            mcp_capacity_long_poll=4,
            code_map_refresh_quiet_delay_ms=300,
            code_map_refresh_max_delay_ms=2000,
            jobs_idle_poll_ms=100,
            code_map_cache_reuse_enabled=False,
        ),
    )


def _seed_inherited_credentials(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    monkeypatch.setenv("CU_PLATFORM_SECRET", "inherited-platform-secret")
    monkeypatch.setenv("CU_PROJECT_SECRET", "inherited-project-secret")
    monkeypatch.setenv("FORGE_DOCS_SERVICE_BEARER", "bounded-docs-token")
    return dict(os.environ)


def test_dedicated_local_mcp_disables_shared_redis_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The SQLite-owned MCP slice must start when shared Redis is absent."""
    config = SimpleNamespace(
        shield=SimpleNamespace(enabled=False, url=""),
        redis=SimpleNamespace(enabled=True, url="redis://localhost:6379/0"),
        security=SimpleNamespace(platform_secret="local-platform-secret", project_secret=""),
        forge=SimpleNamespace(
            mcp_brain_port=50151,
            mcp_brain_runtime_dir=Path("/tmp/contextunity-test-mcp-runtime"),
            mcp_capacity_global=12,
            mcp_capacity_heavy=2,
            mcp_capacity_long_poll=4,
            code_map_refresh_quiet_delay_ms=300,
            code_map_refresh_max_delay_ms=2000,
            jobs_idle_poll_ms=100,
            code_map_cache_reuse_enabled=False,
        ),
    )
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    workspace_root = Path("/canonical/contextunity-worktree")
    monkeypatch.setattr(
        "contextunity.cli.local.runtime_env.resolve_local_mcp_workspace_root",
        lambda: workspace_root,
    )

    from contextunity.cli.local.runtime_env import build_mcp_runtime_env_overrides

    overrides = build_mcp_runtime_env_overrides(workspace_root=workspace_root)

    assert overrides["REDIS_ENABLED"] == "0"
    assert overrides["REDIS_URL"] == ""
    assert overrides["CU_BRAIN_GRPC_URL"] == "127.0.0.1:50151"
    assert overrides["CU_FORGE_MCP_CAPACITY_GLOBAL"] == "12"
    assert overrides["CU_FORGE_MCP_CAPACITY_HEAVY"] == "2"
    assert overrides["CU_FORGE_MCP_CAPACITY_LONG_POLL"] == "4"
    assert overrides["CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS"] == "300"
    assert overrides["CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS"] == "2000"
    assert overrides["CU_FORGE_JOBS_IDLE_POLL_MS"] == "100"
    assert overrides["CU_FORGE_MCP_RUNTIME_DIR"] == "/tmp/contextunity-test-mcp-runtime"
    assert overrides["MONOREPO_ROOT"] == str(workspace_root)
    assert overrides["FORGE_WORKSPACE_ROOT"] == str(workspace_root)
    assert "CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED" not in overrides


@pytest.mark.parametrize("worktree_kind", ["non_git", "malformed", "escaped", "unreadable"])
def test_local_mcp_workspace_root_accepts_only_contained_readable_git_worktrees(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, worktree_kind: str
) -> None:
    from contextunity.cli.local import runtime_env

    invocation = tmp_path / "invocation"
    invocation.mkdir()
    monkeypatch.chdir(invocation)
    if worktree_kind == "unreadable":

        def denied_access(_path: os.PathLike[str] | str, _mode: int) -> bool:
            return False

        monkeypatch.setattr(runtime_env.os, "access", denied_access)
    else:
        common_dir = tmp_path / "common"
        common_dir.mkdir()
        stdout = "" if worktree_kind == "non_git" else "true\nrelative\n/common\n"
        if worktree_kind == "escaped":
            escaped = tmp_path / "escaped"
            escaped.mkdir()
            stdout = f"true\n{escaped}\n{common_dir}\n"

        def git_result(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess((), 0, stdout, "")

        monkeypatch.setattr(runtime_env.subprocess, "run", git_result)
    with pytest.raises(RuntimeError, match="Git worktree|escaped the invocation"):
        runtime_env.resolve_local_mcp_workspace_root()


def test_stdio_mcp_children_confine_runtime_platform_secret_and_restore_parent_after_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from contextunity.cli.local.runtime_env import mcp_runtime_environment

    config = _disabled_secret_config()
    config.redis = SimpleNamespace(enabled=True, url="redis://localhost:6379/0")
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    subprocess.run(["git", "init", "--quiet", str(workspace)], check=True)
    monkeypatch.chdir(workspace)
    parent_env = _seed_inherited_credentials(monkeypatch)

    with mcp_runtime_environment() as workspace_root:
        assert workspace_root == workspace.resolve()
        assert os.environ["REDIS_ENABLED"] == "0"
        assert os.environ["REDIS_URL"] == ""
        assert os.environ["MONOREPO_ROOT"] == str(workspace.resolve())
    assert dict(os.environ) == parent_env
