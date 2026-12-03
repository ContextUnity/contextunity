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
    from contextunity.core.operator_credentials import CredentialProfile, save_profile

    config_dir = tmp_path_factory.mktemp("cli-config")
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("TERM", "dumb")
    monkeypatch.setenv("COLUMNS", "240")
    monkeypatch.setenv("_TYPER_FORCE_DISABLE_TERMINAL", "1")
    monkeypatch.setenv("TERMINAL_WIDTH", "240")
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("PY_COLORS", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CONTEXTUNITY_CONFIG_DIR", raising=False)
    import typer.rich_utils as rich_utils

    monkeypatch.setattr(rich_utils, "FORCE_TERMINAL", False)
    monkeypatch.setattr(rich_utils, "COLOR_SYSTEM", None)
    monkeypatch.setattr(rich_utils, "MAX_WIDTH", 240)
    monkeypatch.delenv("CU_CONTEXTUNITY_CONFIG_FILE", raising=False)
    monkeypatch.delenv("CU_BRAIN_GRPC_URL", raising=False)
    for key in ("CU_TOKEN", "CU_OPERATOR_PROFILE", "CU_PROFILE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(config_dir / "credentials.json"))
    for name in ("local", "remote"):
        save_profile(name, CredentialProfile(token=f"{name}-bearer", kind=name, exp_unix=4e9, minted_at="2026-12-03"))
    reset_cli_config()
    reset_core_config()
    yield
    reset_cli_config()
    reset_core_config()
