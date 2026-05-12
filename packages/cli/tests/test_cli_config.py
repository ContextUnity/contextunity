"""Tests for CliConfig model and config loading."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from contextunity.cli.config import CliConfig, CliSection, get_cli_config, reset_cli_config
from pydantic import ValidationError


class TestCliSection:
    """Tests for CliSection defaults and overrides."""

    def test_defaults(self) -> None:
        section = CliSection()
        assert section.default_target == "local"

    def test_custom_target(self) -> None:
        section = CliSection(default_target="stack:staging")
        assert section.default_target == "stack:staging"


class TestCliConfig:
    """Tests for CliConfig model."""

    def test_defaults(self) -> None:
        """CliConfig with no input has sensible defaults."""
        config = CliConfig()
        assert config.cli.default_target == "local"
        assert config.shield.enabled is False
        assert config.shield.url == ""
        assert config.zero.enabled is False
        assert config.zero.url == ""

    def test_cli_section_override(self) -> None:
        """CliConfig accepts nested cli: section."""
        config = CliConfig(cli={"default_target": "stack:prod"})
        assert config.cli.default_target == "stack:prod"

    def test_inherits_shared_config(self) -> None:
        """CliConfig inherits platform fields from ServiceConfig."""
        config = CliConfig(local_mode=True)
        assert config.local_mode is True
        # ServiceConfig-level endpoint defaults are preserved.
        assert config.shield_url == "localhost:50054"
        assert config.zero_url == "localhost:50053"

    def test_extra_fields_ignored(self) -> None:
        """CliConfig ignores unknown service sections (brain:, router:, etc.)."""
        config = CliConfig(
            cli={"default_target": "local"},
            brain={"grpc_port": 50051},
            router={"grpc_port": 50050},
        )
        assert config.cli.default_target == "local"
        # Extra fields are silently ignored (ServiceConfig has extra="ignore")
        assert not hasattr(config, "brain")


class TestCliConfigFromYaml:
    """Tests for loading CliConfig from YAML files."""

    def test_load_from_yaml(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """CliConfig loads from contextunity.yml via standard factory."""
        config_file = tmp_path / "contextunity.yml"
        config_file.write_text(
            textwrap.dedent("""\
            redis:
              enabled: false
            cli:
              default_target: local
            brain:
              grpc_port: 50051
        """)
        )

        monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
        # Clear any cached singleton
        reset_cli_config()

        config = get_cli_config()
        assert config.cli.default_target == "local"
        assert config.redis.enabled is False

        # Cleanup
        reset_cli_config()

    def test_load_custom_target(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """CliConfig reads custom default_target from YAML."""
        config_file = tmp_path / "contextunity.yml"
        config_file.write_text(
            textwrap.dedent("""\
            cli:
              default_target: stack:staging
        """)
        )

        monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
        reset_cli_config()

        config = get_cli_config()
        assert config.cli.default_target == "stack:staging"

        reset_cli_config()

    def test_missing_cli_section_uses_defaults(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """When contextunity.yml has no cli: section, defaults are used."""
        config_file = tmp_path / "contextunity.yml"
        config_file.write_text("redis:\n  enabled: false\n")

        monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
        reset_cli_config()

        config = get_cli_config()
        assert config.cli.default_target == "local"
        assert config.shield.enabled is False
        assert config.zero.enabled is False

        reset_cli_config()

    def test_external_service_sections(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """CliConfig reads shield/zero external service flags from YAML."""
        config_file = tmp_path / "contextunity.yml"
        config_file.write_text(
            textwrap.dedent(
                """\
                shield:
                  enabled: true
                  url: shield.remote:50054
                zero:
                  enabled: true
                  url: zero.remote:50053
                """
            )
        )

        monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
        reset_cli_config()

        config = get_cli_config()
        assert config.shield.enabled is True
        assert config.shield.url == "shield.remote:50054"
        assert config.zero.enabled is True
        assert config.zero.url == "zero.remote:50053"

        reset_cli_config()


class TestExternalServiceSection:
    """Strict shield/zero integration rules."""

    def test_url_without_explicit_enabled_stays_off(self) -> None:
        """Omitting enabled defaults to false; URL alone does not enable wiring."""
        config = CliConfig(shield={"url": "shield.example:50054"})
        assert config.shield.enabled is False
        assert config.shield.url == "shield.example:50054"

    def test_enabled_true_requires_non_empty_url(self) -> None:
        with pytest.raises(ValidationError):
            CliConfig(shield={"enabled": True, "url": ""})

    def test_unknown_keys_rejected_under_shield(self) -> None:
        with pytest.raises(ValidationError):
            CliConfig(shield={"enabled": False, "url": "", "typo_field": True})


class TestCliConfigSingleton:
    """Tests for singleton lifecycle."""

    def test_singleton_returns_same_instance(self) -> None:
        """get_cli_config returns the same instance on repeated calls."""
        reset_cli_config()
        a = get_cli_config()
        b = get_cli_config()
        assert a is b
        reset_cli_config()

    def test_reset_creates_new_instance(self) -> None:
        """reset_cli_config forces a new instance on next get."""
        reset_cli_config()
        a = get_cli_config()
        reset_cli_config()
        b = get_cli_config()
        assert a is not b
        reset_cli_config()
