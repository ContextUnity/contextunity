"""ShieldConfig settings and the modules the Shield package exposes."""

from __future__ import annotations

import re
from importlib import import_module
from pathlib import Path

import contextunity.shield
import pytest
from contextunity.shield.config import ShieldConfig, load_config
from contextunity.shield.firewall import Severity
from contextunity.shield.firewall.shield import DEFAULT_MAX_INPUT_CHARS
from pydantic import ValidationError

_REMOVED_FIELDS = (
    "shield_encryption_backend",
    "shield_encryption_key",
    "shield_secret_acl_path",
    "shield_audit_log_path",
)


def test_scan_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    config = load_config()
    assert (config.shield_scan_max_chars, config.shield_scan_block_severity) == (DEFAULT_MAX_INPUT_CHARS, "HIGH")

    monkeypatch.setenv("SHIELD_SCAN_MAX_CHARS", "1")
    for severity in Severity:
        monkeypatch.setenv("SHIELD_SCAN_BLOCK_SEVERITY", severity.name)
        config = load_config()
        assert (config.shield_scan_max_chars, config.shield_scan_block_severity) == (1, severity.name)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("shield_scan_max_chars", 0),
        ("shield_scan_block_severity", "NONE"),
        *((name, "fernet") for name in _REMOVED_FIELDS),
    ],
)
def test_config_rejects_invalid_scan_settings_and_removed_fields(name: str, value: object) -> None:
    with pytest.raises(ValidationError, match=name):
        ShieldConfig.model_validate({name: value})


def test_every_setting_of_the_example_file_loads(tmp_path: Path) -> None:
    example = Path(__file__).parents[1] / "shield.yaml.example"
    config_file = tmp_path / "shield.yml"
    for text in (
        example.read_text(encoding="utf-8"),
        re.sub(r"^# (?=[a-z_]+: )", "", example.read_text(encoding="utf-8"), flags=re.MULTILINE),
    ):
        config_file.write_text(text, encoding="utf-8")
        config = load_config(str(config_file))
    assert {
        "shield_db_path",
        "shield_secret_store_key_version",
        "shield_scan_block_severity",
    } <= config.model_fields_set


def test_environment_of_removed_fields_does_not_break_loading(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deployments still export these variables; loading ignores them."""
    for name in _REMOVED_FIELDS:
        monkeypatch.setenv(name.upper(), "leftover")
    assert "leftover" not in str(load_config().model_dump())


@pytest.mark.parametrize(
    "module",
    [
        "policy",
        "delegation",
        "middleware",
        "compliance",
        "compliance_checks",
        "compliance_models",
        "compliance_tls",
        "telemetry",
        "tls",
    ],
)
def test_package_facade_resolves_without_retired_modules(module: str) -> None:
    for exported in contextunity.shield.__all__:
        assert getattr(contextunity.shield, exported) is not None
    with pytest.raises(ModuleNotFoundError, match=f"contextunity.shield.{module}"):
        import_module(f"contextunity.shield.{module}")
