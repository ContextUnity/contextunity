"""Regression coverage for package-wide CLI config isolation."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.cli.config import get_cli_config, reset_cli_config
from contextunity.core.config import reset_core_config


def test_explicit_cli_config_file_overrides_test_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A test may still select a specific config file after package isolation."""
    config_file = tmp_path / "explicit.yml"
    config_file.write_text("cli:\n  default_target: stack:explicit\n", encoding="utf-8")
    monkeypatch.setenv("CU_CONTEXTUNITY_CONFIG_FILE", str(config_file))
    reset_cli_config()
    reset_core_config()

    assert get_cli_config().cli.default_target == "stack:explicit"
