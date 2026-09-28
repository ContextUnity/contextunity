"""Contracts for retained CLI configuration."""

from __future__ import annotations

import textwrap
from collections.abc import Iterator
from pathlib import Path

import pytest
from contextunity.cli.config import CliConfig, CliSection, get_cli_config, reset_cli_config


@pytest.fixture(autouse=True)
def reset_config() -> Iterator[None]:
    """Keep singleton configuration isolated between tests."""
    reset_cli_config()
    yield
    reset_cli_config()


def test_cli_section_default_and_override() -> None:
    assert CliSection().default_target == "local"
    assert CliSection(default_target="stack:staging").default_target == "stack:staging"


def test_cli_config_retains_shared_and_external_service_defaults() -> None:
    config = CliConfig(local_mode=True)

    assert config.local_mode is True
    assert config.shield.enabled is False
    assert config.shield.url == ""


def test_cli_config_ignores_other_service_sections() -> None:
    config = CliConfig.model_validate({"cli": {"default_target": "local"}, "brain": {"grpc_port": 50051}})

    assert config.cli.default_target == "local"
    assert not hasattr(config, "brain")


def test_cli_config_loads_yaml_and_external_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "contextunity.yml").write_text(
        textwrap.dedent(
            """\
            redis:
              enabled: false
            cli:
              default_target: stack:staging
            shield:
              enabled: true
              url: shield.remote:50054
            """
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))

    config = get_cli_config()

    assert config.redis.enabled is False
    assert config.cli.default_target == "stack:staging"
    assert config.shield.enabled is True
    assert config.shield.url == "shield.remote:50054"


def test_enabled_shield_requires_url() -> None:
    with pytest.raises(ValueError, match="requires a non-empty url"):
        CliConfig.model_validate({"shield": {"enabled": True}})


def test_shield_rejects_unknown_nested_keys() -> None:
    with pytest.raises(ValueError, match="Extra inputs"):
        CliConfig.model_validate({"shield": {"enabled": True, "url": "shield:50054", "unknown": True}})
