"""Credential-path parity for local auth login/status commands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contextunity.core.operator_auth import mint_local_operator_token
from typer.testing import CliRunner

PROJECT_ID = "path-test-project"
PROJECT_SECRET = "path-test-project-secret"


def _write_local_profile(config_dir: Path) -> Path:
    bearer, _, exp = mint_local_operator_token(
        platform_secret=PROJECT_SECRET,
    )
    credentials_path = config_dir / "credentials.json"
    config_dir.mkdir(parents=True)
    credentials_path.write_text(
        json.dumps(
            {
                "version": 1,
                "profiles": {
                    "local": {
                        "token": bearer,
                        "kind": "local-platform-admin",
                        "target": "local",
                        "binding": "platform",
                        "brain_url": "localhost:50051",
                        "exp_unix": exp,
                        "minted_at": "2026-07-15T00:00:00Z",
                    }
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    return credentials_path


def _reset_cli_state() -> None:
    from contextunity.cli.config import reset_cli_config
    from contextunity.core.config import reset_core_config

    reset_cli_config()
    reset_core_config()


@pytest.mark.parametrize("config_source", ["dotenv", "global-option"])
def test_local_auth_status_reports_credentials_path_from_config_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config_source: str,
) -> None:
    from contextunity.cli.main import app

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for key in (
        "CU_CONFIG_DIR",
        "CONTEXTUNITY_CONFIG_DIR",
        "CU_OPERATOR_CREDENTIALS",
        "CU_PLATFORM_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)
    config_dir = tmp_path / f"{config_source}-state"
    credentials_path = _write_local_profile(config_dir)
    monkeypatch.setenv("CU_PLATFORM_SECRET", PROJECT_SECRET)
    command = ["local", "auth", "status", "--json"]
    if config_source == "dotenv":
        # This branch intentionally exercises the fixture-local .env source.
        monkeypatch.setenv("CU_TEST_ALLOW_DOTENV", "1")
        monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
        (tmp_path / ".env").write_text(
            f"CU_CONFIG_DIR={config_dir}\nCU_PLATFORM_SECRET={PROJECT_SECRET}\n",
            encoding="utf-8",
        )
    else:
        command = ["--config-dir", str(config_dir), *command]
    _reset_cli_state()

    result = CliRunner().invoke(app, command)

    assert result.exit_code == 0, result.output
    assert '"profile": "local"' in result.output
    assert f'"path": "{credentials_path}"' in result.output


def test_local_auth_status_reports_checked_credentials_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.main import app

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CU_OPERATOR_CREDENTIALS", raising=False)
    config_dir = tmp_path / "empty-state"
    config_dir.mkdir()
    _reset_cli_state()

    result = CliRunner().invoke(
        app,
        ["--config-dir", str(config_dir), "local", "auth", "status"],
    )

    assert result.exit_code != 0
    assert f"Checked: {config_dir / 'credentials.json'}" in result.output.replace("\n", "")
