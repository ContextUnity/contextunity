from __future__ import annotations

import asyncio
import os
import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn

import pytest


def _disabled_secret_config() -> SimpleNamespace:
    return SimpleNamespace(
        shield=SimpleNamespace(enabled=False, url=""),
        redis=SimpleNamespace(enabled=False, url=""),
        security=SimpleNamespace(
            platform_secret="",
            project_secret="resolved-but-disabled-project-secret",
        ),
        forge=SimpleNamespace(
            mcp_port=50800,
            mcp_brain_port=50151,
            mcp_brain_runtime_dir=Path("/tmp/contextunity-test-mcp-runtime"),
            mcp_doc_embeddings_enabled=False,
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
            mcp_doc_embeddings_enabled=False,
        ),
    )
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)

    from contextunity.cli.local.runtime_env import build_mcp_runtime_env_overrides

    overrides = build_mcp_runtime_env_overrides()

    assert overrides["REDIS_ENABLED"] == "0"
    assert overrides["REDIS_URL"] == ""
    assert overrides["CU_BRAIN_GRPC_URL"] == "127.0.0.1:50151"
    assert overrides["CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED"] == "0"
    assert overrides["WORKER_EMBEDDING_ENRICHMENT_ENABLED"] == "0"
    assert overrides["WORKER_TENANTS"] == ""


def test_http_mcp_child_clears_inherited_credentials_without_mutating_parent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge
    from contextunity.cli.local.runtime_env import build_mcp_runtime_env_overrides

    config = _disabled_secret_config()
    config.redis = SimpleNamespace(enabled=True, url="redis://localhost:6379/0")
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    monkeypatch.setattr("contextunity.core.operator_credentials.load_profile_token", lambda: "operator-token")
    spawned_envs: list[dict[str, str]] = []

    def capture_spawn(
        *,
        name: str,
        cmd: list[str],
        cwd: str | None,
        env: dict[str, str],
        subprocesses: dict[str, subprocess.Popen[bytes]],
        reader_tasks: dict[str, asyncio.Task[None]],
        stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
    ) -> None:
        spawned_envs.append(
            {
                "CU_PLATFORM_SECRET": env["CU_PLATFORM_SECRET"],
                "CU_PROJECT_SECRET": env["CU_PROJECT_SECRET"],
                "REDIS_ENABLED": env["REDIS_ENABLED"],
                "REDIS_URL": env["REDIS_URL"],
            }
        )

    async def stream_output(_name: str, _proc: subprocess.Popen[bytes]) -> None:
        return None

    monkeypatch.setattr(forge, "_spawn_forge_subprocess", capture_spawn)
    parent_env = _seed_inherited_credentials(monkeypatch)

    forge.start_forge_mcp_service(
        mode="embedded",
        env_overrides=build_mcp_runtime_env_overrides(),
        subprocesses={},
        reader_tasks={},
        stream_output_fn=stream_output,
        start_worker=False,
    )

    assert len(spawned_envs) == 1
    assert spawned_envs[0]["CU_PLATFORM_SECRET"] == ""
    assert spawned_envs[0]["CU_PROJECT_SECRET"] == ""
    assert spawned_envs[0]["REDIS_ENABLED"] == "0"
    assert spawned_envs[0]["REDIS_URL"] == ""
    assert dict(os.environ) == parent_env


def test_stdio_mcp_child_clears_inherited_credentials_and_restores_parent_after_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp

    config = _disabled_secret_config()
    config.redis = SimpleNamespace(enabled=True, url="redis://localhost:6379/0")
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    monkeypatch.setattr("contextunity.core.operator_credentials.load_profile_token", lambda: "operator-token")

    released: list[bool] = []
    lease = SimpleNamespace(
        lease_id=None,
        write_enabled=False,
        release=lambda: released.append(True),
    )

    def acquire_lease(_endpoint: str, *, runtime_dir: Path) -> SimpleNamespace:
        return lease

    def build_command(_service: str) -> tuple[list[str], None]:
        return ["forge-mcp"], None

    monkeypatch.setattr("contextunity.cli.local.mcp_brain_runtime.acquire_brain_lease", acquire_lease)
    monkeypatch.setattr(mcp, "build_service_command", build_command)
    child_envs: list[dict[str, str]] = []

    def capture_run(
        _args: list[str],
        *,
        cwd: str | None,
        env: dict[str, str],
        docs_worker: object,
        embedding_thread: object,
    ) -> NoReturn:
        _ = cwd, docs_worker, embedding_thread
        child_envs.append(
            {
                "CU_PLATFORM_SECRET": env["CU_PLATFORM_SECRET"],
                "CU_PROJECT_SECRET": env["CU_PROJECT_SECRET"],
                "REDIS_ENABLED": env["REDIS_ENABLED"],
                "REDIS_URL": env["REDIS_URL"],
            }
        )
        raise RuntimeError("simulated Forge MCP launch failure")

    monkeypatch.setattr(mcp, "_run_forge_with_supervision", capture_run)
    parent_env = _seed_inherited_credentials(monkeypatch)

    with pytest.raises(RuntimeError, match="simulated Forge MCP launch failure"):
        mcp.run_local_mcp_stdio()

    assert released == [True]
    assert len(child_envs) == 1
    assert child_envs[0]["CU_PLATFORM_SECRET"] == ""
    assert child_envs[0]["CU_PROJECT_SECRET"] == ""
    assert child_envs[0]["REDIS_ENABLED"] == "0"
    assert child_envs[0]["REDIS_URL"] == ""
    assert dict(os.environ) == parent_env


def test_mcp_brain_child_preserves_dedicated_redis_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime

    config = _disabled_secret_config()
    config.redis = SimpleNamespace(enabled=True, url="redis://localhost:6379/0")
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    monkeypatch.setattr(mcp_brain_runtime, "build_service_command", lambda _service: (["brain"], None))
    spawned: list[dict[str, str]] = []
    process = SimpleNamespace(pid=1)
    monkeypatch.setattr(
        mcp_brain_runtime.subprocess,
        "Popen",
        lambda *_args, env, **_kwargs: spawned.append(env) or process,
    )

    assert mcp_brain_runtime._start_brain(tmp_path / "brain.log") is process
    assert spawned[0]["REDIS_ENABLED"] == "0"
    assert spawned[0]["REDIS_URL"] == ""
