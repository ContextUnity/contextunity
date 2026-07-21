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


def test_local_auth_status_loads_config_dir_from_dotenv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.main import app
    from contextunity.core.config import resolve_credentials_path

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for key in (
        "CU_CONFIG_DIR",
        "CONTEXTUNITY_CONFIG_DIR",
        "CU_OPERATOR_CREDENTIALS",
        "CU_PLATFORM_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)
    config_dir = tmp_path / "operator-state"
    credentials_path = _write_local_profile(config_dir)
    (tmp_path / ".env").write_text(
        "\n".join(
            (
                f"CU_CONFIG_DIR={config_dir}",
                f"CU_PLATFORM_SECRET={PROJECT_SECRET}",
            )
        )
        + "\n",
        encoding="utf-8",
    )
    _reset_cli_state()

    result = CliRunner().invoke(app, ["local", "auth", "status", "--json"])

    assert result.exit_code == 0, result.output
    assert resolve_credentials_path() == credentials_path
    assert '"profile": "local"' in result.output


def test_local_auth_status_honors_global_config_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.main import app
    from contextunity.core.config import resolve_credentials_path

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CONTEXTUNITY_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CU_OPERATOR_CREDENTIALS", raising=False)
    monkeypatch.setenv("CU_PLATFORM_SECRET", PROJECT_SECRET)
    config_dir = tmp_path / "explicit-state"
    credentials_path = _write_local_profile(config_dir)
    _reset_cli_state()

    result = CliRunner().invoke(
        app,
        ["--config-dir", str(config_dir), "local", "auth", "status", "--json"],
    )

    assert result.exit_code == 0, result.output
    assert resolve_credentials_path() == credentials_path


def test_local_auth_status_reports_checked_credentials_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.main import app

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
    config_dir = tmp_path / "empty-state"
    config_dir.mkdir()
    _reset_cli_state()

    result = CliRunner().invoke(
        app,
        ["--config-dir", str(config_dir), "local", "auth", "status"],
    )

    assert result.exit_code != 0
    assert f"Checked: {config_dir / 'credentials.json'}" in result.output.replace("\n", "")
