from __future__ import annotations

from types import SimpleNamespace

import pytest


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
