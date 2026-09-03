"""Fast fail-closed CLI blackboard-smoke contract."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

runner = CliRunner()
_UNREACHABLE_BRAIN_URL = "127.0.0.1:1"


def test_blackboard_smoke_fails_closed_without_token(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from contextunity.cli.main import app

    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CONTEXTUNITY_CONFIG_DIR", raising=False)
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "no-credentials.json"))

    result = runner.invoke(
        app,
        ["local", "blackboard-smoke", "--tenant", "cli_smoke", "--url", _UNREACHABLE_BRAIN_URL],
    )
    assert result.exit_code != 0
    assert result.exception is not None
    assert "No operator token found" in str(result.exception)
