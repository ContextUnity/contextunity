"""Contracts for retained CLI configuration."""

from __future__ import annotations

import textwrap
from collections.abc import Iterator
from pathlib import Path

import click
import pytest
import typer
from contextunity.cli.client import CLIClient
from contextunity.cli.config import CliConfig, CliSection, get_cli_config, reset_cli_config
from contextunity.core.exceptions import ConfigurationError
from typer.testing import CliRunner

_UNKNOWN = "Unknown operator profile '{}'. Known profiles: {}."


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


@pytest.mark.parametrize("command", [["tenant", "list"], ["fault-spool", "status"]])
@pytest.mark.parametrize(
    ("env", "args", "outcome"),
    [
        ({}, [], "reached local"),
        ({"CU_OPERATOR_PROFILE": "remote"}, [], "reached remote"),
        ({"CU_OPERATOR_PROFILE": "remote"}, ["--profile", "local"], "reached local"),
        ({}, ["--profile", "ghost", "--token-file", "-"], _UNKNOWN.format("ghost", "local, remote")),
        ({"CU_OPERATOR_PROFILE": "ghost", "CU_TOKEN": "bearer"}, [], _UNKNOWN.format("ghost", "local, remote")),
        ({}, ["--profile", ""], _UNKNOWN.format("", "local, remote")),
        ({"CU_OPERATOR_CREDENTIALS": "/nonexistent/c.json"}, [], _UNKNOWN.format("local", "none")),
    ],
)
def test_service_commands_resolve_the_stored_login_profile_or_fail_closed(
    monkeypatch: pytest.MonkeyPatch, command: list[str], env: dict[str, str], args: list[str], outcome: str
) -> None:
    from contextunity.cli.main import app

    for key, value in env.items():
        monkeypatch.setenv(key, value)

    def reach_service(client: CLIClient) -> None:
        raise LookupError(f"reached {client.profile}")

    monkeypatch.setattr(CLIClient, "brain", reach_service)
    monkeypatch.setattr(CLIClient, "router", reach_service)

    result = CliRunner().invoke(app, [*command, *args], input="bearer")

    assert isinstance(result.exception, LookupError if outcome.startswith("reached") else ConfigurationError)
    assert result.exit_code != 0 and outcome in str(result.exception)


def test_only_login_lifecycle_commands_default_profile_to_a_literal() -> None:
    from contextunity.cli.main import app

    stack: list[tuple[str, click.Command]] = [("", typer.main.get_command(app))]
    literal: set[str] = set()
    while stack:
        name, command = stack.pop()
        if isinstance(command, click.Group):
            stack += [(f"{name} {sub}".strip(), cmd) for sub, cmd in command.commands.items()]
        literal |= {name for param in command.params if param.name == "profile" and param.default is not None}

    # They name the profile they write (blackboard 38 D7).
    assert literal == {f"{group} {cmd}" for group in ("auth", "local auth") for cmd in ("login", "status", "logout")}
