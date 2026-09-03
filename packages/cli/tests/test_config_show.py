"""Public config-show secrecy and reachability contracts."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from contextunity.cli.config import CliConfig, reset_cli_config
from contextunity.cli.local import LocalSupervisor
from contextunity.core.config import reset_core_config
from typer.testing import CliRunner

_PLATFORM_SECRET = "platform-secret-value"
_PROJECT_SECRET = "project-secret-value"
_SENSITIVE_URL = "https://operator:shield-token@shield.example:50054"


@pytest.fixture(autouse=True)
def isolated_config_show(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    config_dir = tmp_path / "override-config"
    config_dir.mkdir()
    (config_dir / "contextunity.yml").write_text(
        f"shield:\n  enabled: true\n  url: {_SENSITIVE_URL}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("CU_PLATFORM_SECRET", _PLATFORM_SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", _PROJECT_SECRET)
    monkeypatch.setattr(
        LocalSupervisor,
        "get_external_services_status",
        lambda: [("shield", _SENSITIVE_URL, False, "unreachable")],
    )
    reset_cli_config()
    reset_core_config()
    yield
    reset_core_config()
    reset_cli_config()


def test_config_show_terminal_masks_secrets_and_reports_source_reachability() -> None:
    from contextunity.cli.main import app

    result = CliRunner().invoke(app, ["config", "show"])

    assert result.exit_code == 0, result.output
    assert _PLATFORM_SECRET not in result.output
    assert _PROJECT_SECRET not in result.output
    assert "platform_secret =" in result.output
    assert "project_secret =" in result.output
    assert "contextunity.yml" in result.output
    assert "External Service Reachability" in result.output
    assert "unreachable" in result.output
    assert "shield-token" not in result.output


def test_config_show_json_is_machine_readable_and_masks_unrequested_values() -> None:
    from contextunity.cli.main import app

    result = CliRunner().invoke(app, ["config", "show", "--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["found_files"] == ["contextunity.yml"]
    assert payload["show_secrets"] is False
    assert payload["shield"]["enabled"] is True
    assert payload["shield"]["url"] != _SENSITIVE_URL
    assert "shield-token" not in result.output
    assert payload["external_services"] == [
        {"name": "shield", "endpoint": payload["shield"]["url"], "reachable": False, "detail": "unreachable"}
    ]


def test_config_show_resets_cached_config_between_public_invocations(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from contextunity.cli.main import app

    config_dir_ambient = tmp_path / "config-ambient"
    config_dir_a = tmp_path / "config-a"
    config_dir_b = tmp_path / "config-b"
    config_urls = {
        config_dir_ambient: "https://ambient.example:50054",
        config_dir_a: "https://a.example:50054",
        config_dir_b: "https://b.example:50054",
    }
    for config_dir, url in config_urls.items():
        config_dir.mkdir()
        (config_dir / "contextunity.yml").write_text(
            f"shield:\n  enabled: true\n  url: {url}\n",
            encoding="utf-8",
        )
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir_ambient))

    runner = CliRunner()
    first = runner.invoke(
        app,
        ["--config-dir", str(config_dir_a), "config", "show", "--json", "--show-secrets"],
    )
    assert os.environ["CU_CONFIG_DIR"] == str(config_dir_ambient)
    second = runner.invoke(app, ["config", "show", "--json", "--show-secrets"])
    assert os.environ["CU_CONFIG_DIR"] == str(config_dir_ambient)
    third = runner.invoke(
        app,
        ["--config-dir", str(config_dir_b), "config", "show", "--json", "--show-secrets"],
    )
    assert os.environ["CU_CONFIG_DIR"] == str(config_dir_ambient)
    fourth = runner.invoke(app, ["config", "show", "--json", "--show-secrets"])

    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    assert third.exit_code == 0, third.output
    assert fourth.exit_code == 0, fourth.output
    first_payload = json.loads(first.output)
    second_payload = json.loads(second.output)
    third_payload = json.loads(third.output)
    fourth_payload = json.loads(fourth.output)
    assert first_payload["config_dir_env"] == str(config_dir_a)
    assert first_payload["shield"]["url"] == config_urls[config_dir_a]
    assert second_payload["config_dir_env"] == str(config_dir_ambient)
    assert second_payload["shield"]["url"] == config_urls[config_dir_ambient]
    assert third_payload["config_dir_env"] == str(config_dir_b)
    assert third_payload["shield"]["url"] == config_urls[config_dir_b]
    assert fourth_payload["config_dir_env"] == str(config_dir_ambient)
    assert fourth_payload["shield"]["url"] == config_urls[config_dir_ambient]
    assert os.environ["CU_CONFIG_DIR"] == str(config_dir_ambient)


def test_config_show_restores_an_absent_config_dir_after_each_public_invocation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from contextunity.cli.main import app

    config_dir = tmp_path / "ambient-config"
    config_dir.mkdir()
    (config_dir / "contextunity.yml").write_text(
        "shield:\n  enabled: true\n  url: https://absent.example:50054\n",
        encoding="utf-8",
    )
    home_dir = tmp_path / "home"
    home_dir.mkdir()
    monkeypatch.delenv("CU_CONFIG_DIR")
    monkeypatch.setenv("HOME", str(home_dir))

    runner = CliRunner()
    explicit = runner.invoke(app, ["--config-dir", str(config_dir), "config", "show", "--json"])
    assert "CU_CONFIG_DIR" not in os.environ
    default = runner.invoke(app, ["config", "show", "--json"])

    assert explicit.exit_code == 0, explicit.output
    assert default.exit_code == 0, default.output
    assert json.loads(explicit.output)["config_dir_env"] == str(config_dir)
    default_payload = json.loads(default.output)
    assert default_payload["config_dir_env"] is None
    assert default_payload["resolved_dir"] == str(home_dir / ".contextunity")
    assert "CU_CONFIG_DIR" not in os.environ


def test_config_show_restores_an_empty_config_dir_after_each_public_invocation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from contextunity.cli.main import app

    config_dir = tmp_path / "explicit-config"
    config_dir.mkdir()
    (config_dir / "contextunity.yml").write_text(
        "shield:\n  enabled: true\n  url: https://empty.example:50054\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CU_CONFIG_DIR", "")

    result = CliRunner().invoke(app, ["--config-dir", str(config_dir), "config", "show", "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["config_dir_env"] == str(config_dir)
    assert os.environ["CU_CONFIG_DIR"] == ""


def test_config_show_parse_failure_preserves_the_ambient_config_dir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from contextunity.cli.main import app

    config_dir = tmp_path / "ambient-config"
    config_dir.mkdir()
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))

    result = CliRunner().invoke(app, ["--config-dir", str(tmp_path / "override"), "config", "show", "--unknown"])

    assert result.exit_code == 2, result.output
    assert os.environ["CU_CONFIG_DIR"] == str(config_dir)


def test_config_show_command_error_restores_the_ambient_config_dir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from contextunity.cli.main import app

    config_dir = tmp_path / "ambient-config"
    config_dir.mkdir()
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))

    def fail_config_load() -> CliConfig:
        raise RuntimeError("config load failed")

    monkeypatch.setattr("contextunity.cli.config.get_cli_config", fail_config_load)
    result = CliRunner().invoke(app, ["--config-dir", str(tmp_path / "override"), "config", "show", "--json"])

    assert result.exit_code == 1
    assert isinstance(result.exception, RuntimeError)
    assert os.environ["CU_CONFIG_DIR"] == str(config_dir)


def test_config_show_secrets_opt_in_reveals_configured_values() -> None:
    from contextunity.cli.main import app

    result = CliRunner().invoke(app, ["config", "show", "--show-secrets"])

    assert result.exit_code == 0, result.output
    assert _PLATFORM_SECRET in result.output
    assert _PROJECT_SECRET in result.output
    assert _SENSITIVE_URL in result.output
