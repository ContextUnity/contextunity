"""Shared CLI test isolation fixtures."""

from __future__ import annotations

from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def isolate_cli_config(
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    """Prevent cached CLI and Core config from reading operator configuration."""
    from contextunity.cli.config import reset_cli_config
    from contextunity.core.config import reset_core_config

    config_dir = tmp_path_factory.mktemp("cli-config")
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))
    monkeypatch.delenv("CONTEXTUNITY_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CU_CONTEXTUNITY_CONFIG_FILE", raising=False)
    monkeypatch.delenv("CU_FORGE_JOBS_IDLE_POLL_MS", raising=False)
    monkeypatch.delenv("CU_BRAIN_GRPC_URL", raising=False)
    reset_cli_config()
    reset_core_config()
    yield
    reset_cli_config()
    reset_core_config()
