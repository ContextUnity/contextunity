"""Safe local configuration bootstrap contracts."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.cli.main import app
from typer.testing import CliRunner


def test_config_init_merges_existing_local_env_without_replacing_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "CUSTOM_VALUE=keep-me\nCU_PLATFORM_SECRET=operator-provided-secret",
        encoding="utf-8",
    )
    config_dir = tmp_path / "config"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))
    monkeypatch.delenv("CU_PLATFORM_SECRET", raising=False)

    result = CliRunner().invoke(app, ["config", "init", "--yes"])

    assert result.exit_code == 0
    content = env_path.read_text(encoding="utf-8")
    assert "CUSTOM_VALUE=keep-me" in content
    assert f"CU_CONFIG_DIR={config_dir}" in content
    assert "CU_PLATFORM_SECRET=operator-provided-secret" in content
    assert content.count("CU_PLATFORM_SECRET=") == 1
    assert env_path.stat().st_mode & 0o777 == 0o600
    assert (config_dir / "contextunity.yml").is_file()


def test_config_init_promotes_legacy_secret_for_default_no_shield_posture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("CU_PROJECT_SECRET=legacy-project-secret", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.delenv("CU_PLATFORM_SECRET", raising=False)

    result = CliRunner().invoke(app, ["config", "init", "--yes"])

    assert result.exit_code == 0
    lines = env_path.read_text(encoding="utf-8").splitlines()
    platform_lines = [line for line in lines if line.startswith("CU_PLATFORM_SECRET=")]
    assert len(platform_lines) == 1
    assert platform_lines[0] == "CU_PLATFORM_SECRET=legacy-project-secret"
    assert "CU_PROJECT_SECRET=legacy-project-secret" in lines


def test_config_init_keeps_shield_project_bootstrap_distinct(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("CU_PROJECT_SECRET=project-bootstrap-secret", encoding="utf-8")
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "contextunity.yml").write_text(
        "shield:\n  enabled: true\n  url: localhost:50054\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))
    monkeypatch.delenv("CU_PLATFORM_SECRET", raising=False)

    result = CliRunner().invoke(app, ["config", "init"], input="n\n")

    assert result.exit_code == 0
    lines = env_path.read_text(encoding="utf-8").splitlines()
    platform_lines = [line for line in lines if line.startswith("CU_PLATFORM_SECRET=")]
    assert len(platform_lines) == 1
    assert platform_lines[0] != "CU_PLATFORM_SECRET=project-bootstrap-secret"
    assert "CU_PROJECT_SECRET=project-bootstrap-secret" in lines
