"""CLI configuration isolation for root-owned lifecycle integration tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def isolate_cli_config(
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    """Prevent lifecycle tests from inheriting operator CLI configuration."""
    from contextunity.cli.config import reset_cli_config
    from contextunity.forge.config import reset_config

    config_dir = tmp_path_factory.mktemp("cli-config")
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))
    monkeypatch.delenv("CONTEXTUNITY_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CU_CONTEXTUNITY_CONFIG_FILE", raising=False)
    monkeypatch.delenv("MONOREPO_ROOT", raising=False)
    monkeypatch.delenv("FORGE_WORKSPACE_ROOT", raising=False)
    monkeypatch.delenv("FORGE_WORKSPACE_CACHE_ROOT", raising=False)
    monkeypatch.delenv("CU_FORGE_JOBS_IDLE_POLL_MS", raising=False)
    monkeypatch.delenv("CU_BRAIN_GRPC_URL", raising=False)
    reset_cli_config()
    reset_config()
    yield
    reset_config()
    reset_cli_config()
