"""Safe local .env bootstrap contract."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.cli.commands.config import _merge_local_env


def test_local_env_merge_preserves_existing_values_and_permissions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "CUSTOM_VALUE=keep-me\nCU_CONFIG_DIR=/existing/config\nCU_PLATFORM_SECRET=existing-secret\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CU_PLATFORM_SECRET", raising=False)

    _merge_local_env(env_path, config_dir=tmp_path / "new-config", shield_enabled=False)

    content = env_path.read_text(encoding="utf-8")
    assert "CUSTOM_VALUE=keep-me" in content
    assert "CU_CONFIG_DIR=/existing/config" in content
    assert "CU_PLATFORM_SECRET=existing-secret" in content
    assert content.count("CU_PLATFORM_SECRET=") == 1
    assert env_path.stat().st_mode & 0o777 == 0o600


def test_no_shield_local_env_migrates_legacy_secret_without_conflict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("CU_PROJECT_SECRET=legacy-bootstrap\nUNRELATED=yes\n", encoding="utf-8")
    monkeypatch.delenv("CU_PLATFORM_SECRET", raising=False)

    _merge_local_env(env_path, config_dir=tmp_path / "config", shield_enabled=False)

    lines = env_path.read_text(encoding="utf-8").splitlines()
    platform_lines = [line for line in lines if line.startswith("CU_PLATFORM_SECRET=")]
    assert len(platform_lines) == 1
    assert platform_lines[0] == "CU_PLATFORM_SECRET=legacy-bootstrap"
    assert "CU_PROJECT_SECRET=legacy-bootstrap" in lines
    assert "UNRELATED=yes" in lines


def test_shield_local_env_keeps_project_bootstrap_distinct(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("CU_PROJECT_SECRET=project-bootstrap\n", encoding="utf-8")
    monkeypatch.delenv("CU_PLATFORM_SECRET", raising=False)
    monkeypatch.setattr("contextunity.cli.commands.config.secrets.token_urlsafe", lambda _size: "platform-root")

    _merge_local_env(env_path, config_dir=tmp_path / "config", shield_enabled=True)

    lines = env_path.read_text(encoding="utf-8").splitlines()
    assert "CU_PLATFORM_SECRET=platform-root" in lines
    assert "CU_PROJECT_SECRET=project-bootstrap" in lines
