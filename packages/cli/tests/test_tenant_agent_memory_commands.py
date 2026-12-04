"""Fast fail-closed and static CLI command contracts."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from typer.testing import CliRunner

runner = CliRunner()
_UNREACHABLE_BRAIN_URL = "127.0.0.1:1"


def test_tenant_list_fails_closed_without_token(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from contextunity.cli.main import app

    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CONTEXTUNITY_CONFIG_DIR", raising=False)
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "no-credentials.json"))

    result = runner.invoke(app, ["tenant", "list", "--url", _UNREACHABLE_BRAIN_URL])
    assert result.exit_code != 0
    assert result.exception is not None
    assert "Unknown operator profile 'local'" in str(result.exception)


def _profile_option_defaults() -> dict[str, object]:
    """Map every command or group path declaring ``--profile`` to its declared default."""
    import click
    import typer
    from contextunity.cli.main import app

    defaults: dict[str, object] = {}

    def walk(command: click.Command, path: tuple[str, ...]) -> None:
        for param in command.params:
            if "--profile" in param.opts:
                defaults[" ".join(path)] = param.default
        if isinstance(command, click.Group):
            for name, sub in command.commands.items():
                walk(sub, (*path, name))

    walk(typer.main.get_command(app), ())
    return defaults


def test_only_login_groups_pin_a_profile_name() -> None:
    """Operator commands leave ``--profile`` unset so ``CLIClient`` applies the documented resolution."""
    defaults = _profile_option_defaults()
    pinned = {path: default for path, default in defaults.items() if default is not None}

    assert len(defaults) >= 36
    assert pinned == {
        "auth login": "remote",
        "auth logout": "remote",
        "auth status": "remote",
        "local auth login": "local",
        "local auth logout": "local",
        "local auth status": "local",
    }


_OPERATOR_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("tenant", "list"),
    ("agent", "traces"),
    ("forge", "status"),
    ("debug", "cases", "--tenant", "tenant-a"),
    ("fault-spool", "status"),
    ("memory", "synapses", "query"),
    ("memory", "engrams", "list"),
    ("memory", "cells", "search", "--tenant", "tenant-a", "--query", "q"),
    ("memory", "edges", "list", "--tenant", "tenant-a", "--entrypoint", "00000000-0000-4000-8000-000000000001"),
    ("memory", "retrieve", "--query", "q", "--explain"),
)


@pytest.fixture
def stored_local_profile(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Store a real ``local`` platform profile minted for unreachable loopback endpoints."""
    from contextunity.cli.commands.local_auth import run_local_auth_login
    from contextunity.cli.config import reset_cli_config
    from contextunity.core.config import reset_core_config

    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_OPERATOR_PROFILE", raising=False)
    monkeypatch.delenv("CU_PROFILE", raising=False)
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "credentials.json"))
    monkeypatch.setenv("CU_PLATFORM_SECRET", "profile-default-secret")
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", _UNREACHABLE_BRAIN_URL)
    monkeypatch.setenv("CU_ROUTER_GRPC_URL", _UNREACHABLE_BRAIN_URL)
    reset_cli_config()
    reset_core_config()
    _ = run_local_auth_login(profile="local")


@pytest.mark.parametrize(
    ("command", "selector", "token_resolved"),
    [
        *(pytest.param(command, {}, True, id=f"default-local: {' '.join(command)}") for command in _OPERATOR_COMMANDS),
        *(
            pytest.param(command, {"flag": "missing"}, False, id=f"unknown-flag: {' '.join(command)}")
            for command in _OPERATOR_COMMANDS
        ),
        pytest.param(_OPERATOR_COMMANDS[0], {"env": "missing"}, False, id="unknown-CU_OPERATOR_PROFILE"),
        pytest.param(_OPERATOR_COMMANDS[0], {"env": "missing", "flag": "local"}, True, id="flag-wins-over-env"),
    ],
)
def test_operator_commands_resolve_the_active_profile(
    command: tuple[str, ...],
    selector: dict[str, str],
    token_resolved: bool,
    stored_local_profile: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No flag means ``CU_OPERATOR_PROFILE`` then ``local``; an unknown profile fails closed before any RPC."""
    from contextunity.cli.main import app
    from contextunity.core.exceptions import ConfigurationError, PlatformServiceError

    if "env" in selector:
        monkeypatch.setenv("CU_OPERATOR_PROFILE", selector["env"])
    argv = [*command, "--profile", selector["flag"]] if "flag" in selector else list(command)

    result = runner.invoke(app, argv)

    assert result.exit_code != 0
    if token_resolved:
        assert isinstance(result.exception, PlatformServiceError), result.output
        assert "UNAVAILABLE" in str(result.exception)
    else:
        assert isinstance(result.exception, ConfigurationError), result.output
        assert "Unknown operator profile 'missing'" in str(result.exception)


@pytest.mark.parametrize(
    ("selector", "expected"),
    [
        pytest.param({"flag": "missing"}, "Unknown operator profile 'missing'", id="missing-profile"),
        pytest.param({"token": "not-a-signed-bearer"}, "", id="invalid-bearer"),
    ],
)
def test_agent_run_reports_an_unresolvable_credential_as_one_clean_diagnostic(
    selector: dict[str, str],
    expected: str,
    stored_local_profile: None,
) -> None:
    from contextunity.cli.main import app
    from contextunity.core.exceptions import ConfigurationError

    argv = ["agent", "run", "project:graph"]
    if "flag" in selector:
        argv += ["--profile", selector["flag"]]
    stdin_text: str | None = None
    if "token" in selector:
        argv += ["--token-file", "-"]
        stdin_text = selector["token"]

    result = runner.invoke(app, argv, input=stdin_text)

    assert result.exit_code == 1, result.output
    if "flag" in selector:
        assert isinstance(result.exception, ConfigurationError), repr(result.exception)
        assert expected in str(result.exception)
    else:
        assert isinstance(result.exception, SystemExit), repr(result.exception)
        assert "Cannot resolve an operator token for agent run" in result.output
        assert expected in result.output
    assert "Traceback" not in result.output
    assert "not-a-signed-bearer" not in result.output


def test_debug_commands_import_no_storage_redis_or_exporter_fallback() -> None:
    from contextunity.cli.commands import debug

    source = Path(debug.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module is not None}
    forbidden_prefixes = ("contextunity.brain.storage", "redis", "opentelemetry", "langfuse")
    assert not {module for module in imported if module.startswith(forbidden_prefixes)}
