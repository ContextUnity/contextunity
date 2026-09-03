"""Tests for CliConfig model and config loading."""

from __future__ import annotations

import textwrap
from collections.abc import Iterator
from pathlib import Path

import pytest
from contextunity.cli.config import CliConfig, CliSection, ForgeSection, get_cli_config, reset_cli_config
from pydantic import ValidationError


@pytest.fixture(autouse=True)
def isolate_runtime_poll_override(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep production lifecycle environment mutation out of config parsing tests."""
    monkeypatch.delenv("CU_FORGE_JOBS_IDLE_POLL_MS", raising=False)
    reset_cli_config()
    yield
    reset_cli_config()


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

    def test_cli_section_override(self) -> None:
        """CliConfig accepts nested cli: section."""
        config = CliConfig.model_validate({"cli": {"default_target": "stack:prod"}})
        assert config.cli.default_target == "stack:prod"

    def test_inherits_shared_config(self) -> None:
        """CliConfig inherits platform fields from ServiceConfig."""
        config = CliConfig(local_mode=True)
        assert config.local_mode is True
        assert config.shield_url == ""

    def test_extra_fields_ignored(self) -> None:
        """CliConfig ignores unknown service sections (brain:, router:, etc.)."""
        config = CliConfig.model_validate(
            {
                "cli": {"default_target": "local"},
                "brain": {"grpc_port": 50051},
                "router": {"grpc_port": 50050},
            }
        )
        assert config.cli.default_target == "local"
        # Extra fields are silently ignored (ServiceConfig has extra="ignore")
        assert not hasattr(config, "brain")


class TestForgeCapacityConfig:
    def test_defaults(self) -> None:
        section = ForgeSection()

        assert section.mcp_capacity_global == 12
        assert section.mcp_capacity_heavy == 5
        assert section.mcp_capacity_long_poll == 4

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("mcp_capacity_global", 0),
            ("mcp_capacity_global", 65),
            ("mcp_capacity_heavy", 0),
            ("mcp_capacity_long_poll", 0),
        ],
    )
    def test_rejects_out_of_bounds_values(self, field: str, value: int) -> None:
        with pytest.raises(ValidationError):
            ForgeSection.model_validate({field: value})

    @pytest.mark.parametrize("field", ["mcp_capacity_heavy", "mcp_capacity_long_poll"])
    def test_rejects_class_limit_above_global(self, field: str) -> None:
        values = {
            "mcp_capacity_global": 3,
            "mcp_capacity_heavy": 1,
            "mcp_capacity_long_poll": 1,
            field: 4,
        }
        with pytest.raises(ValidationError, match="must not exceed"):
            ForgeSection.model_validate(values)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("code_map_refresh_quiet_delay_ms", -1),
            ("code_map_refresh_quiet_delay_ms", 5001),
            ("code_map_refresh_max_delay_ms", -1),
            ("code_map_refresh_max_delay_ms", 30001),
            ("jobs_idle_poll_ms", 49),
            ("jobs_idle_poll_ms", 5001),
        ],
    )
    def test_rejects_scheduling_values_outside_strict_bounds(self, field: str, value: int) -> None:
        with pytest.raises(ValidationError):
            ForgeSection.model_validate({field: value})

    def test_rejects_refresh_max_delay_below_quiet_delay(self) -> None:
        with pytest.raises(ValidationError, match="must not be less than quiet delay"):
            ForgeSection.model_validate(
                {
                    "code_map_refresh_quiet_delay_ms": 501,
                    "code_map_refresh_max_delay_ms": 500,
                }
            )

    def test_accepts_zero_refresh_debounce(self) -> None:
        section = ForgeSection.model_validate(
            {
                "code_map_refresh_quiet_delay_ms": 0,
                "code_map_refresh_max_delay_ms": 0,
            }
        )

        assert section.code_map_refresh_quiet_delay_ms == 0
        assert section.code_map_refresh_max_delay_ms == 0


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

    def test_mcp_runtime_base_dir_resolves_through_cli_config(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "contextunity.yml").write_text("{}\n")
        runtime_base = tmp_path / "runtime"
        monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))
        monkeypatch.setenv("CU_FORGE_MCP_BRAIN_PORT", "51151")
        monkeypatch.setenv("CU_FORGE_MCP_CAPACITY_GLOBAL", "24")
        monkeypatch.setenv("CU_FORGE_MCP_CAPACITY_HEAVY", "3")
        monkeypatch.setenv("CU_FORGE_MCP_CAPACITY_LONG_POLL", "6")
        monkeypatch.setenv("CU_FORGE_MCP_RUNTIME_BASE_DIR", f"  {runtime_base}  ")
        brain_sqlite_path = tmp_path / "brain-mcp.sqlite3"
        monkeypatch.setenv("CU_BRAIN_SQLITE_PATH", str(brain_sqlite_path))
        reset_cli_config()

        config = get_cli_config()

        assert config.forge.mcp_runtime_base_dir == runtime_base
        assert config.forge.mcp_brain_port == 51151
        assert config.forge.mcp_capacity_global == 24
        assert config.forge.mcp_capacity_heavy == 3
        assert config.forge.mcp_capacity_long_poll == 6
        assert config.forge.mcp_brain_sqlite_path == brain_sqlite_path
        assert config.forge.mcp_brain_runtime_dir.parent == runtime_base
        assert config.forge.mcp_brain_runtime_dir.name.startswith("contextunity-")
        reset_cli_config()

    @pytest.mark.parametrize("runtime_base", ["runtime", "~/runtime", "   "])
    def test_mcp_runtime_base_dir_rejects_non_absolute_values(
        self,
        runtime_base: str,
    ) -> None:
        with pytest.raises(ValidationError, match="mcp_runtime_base_dir"):
            ForgeSection.model_validate({"mcp_runtime_base_dir": runtime_base})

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

        reset_cli_config()

    def test_external_service_sections(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """CliConfig reads shield external service flags from YAML."""
        config_file = tmp_path / "contextunity.yml"
        config_file.write_text(
            textwrap.dedent(
                """\
                shield:
                  enabled: true
                  url: shield.remote:50054
                """
            )
        )

        monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
        reset_cli_config()

        config = get_cli_config()
        assert config.shield.enabled is True
        assert config.shield.url == "shield.remote:50054"

        reset_cli_config()


class TestExternalServiceSection:
    """Strict shield integration rules."""

    def test_url_without_explicit_enabled_stays_off(self) -> None:
        """Omitting enabled defaults to false; URL alone does not enable wiring."""
        config = CliConfig.model_validate({"shield": {"url": "shield.example:50054"}})
        assert config.shield.enabled is False
        assert config.shield.url == "shield.example:50054"

    def test_enabled_true_requires_non_empty_url(self) -> None:
        with pytest.raises(ValidationError):
            CliConfig.model_validate({"shield": {"enabled": True, "url": ""}})

    def test_unknown_keys_rejected_under_shield(self) -> None:
        with pytest.raises(ValidationError):
            CliConfig.model_validate({"shield": {"enabled": False, "url": "", "typo_field": True}})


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


def test_docs_credential_restart_delay_is_before_expiry() -> None:
    from contextunity.cli.local.forge_credentials import (
        credential_restart_delay,
        mint_local_forge_docs_service_bearer,
    )

    bearer = mint_local_forge_docs_service_bearer(platform_secret="s" * 64)

    delay = credential_restart_delay(bearer)

    assert 86_000 < delay <= 86_100
