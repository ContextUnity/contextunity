"""`contextunity agent run` refuses local execution outside the admission rule."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.integration_inproc.cli_platform_support import (
    GRAPH,
    SECRET,
    signed_local_token,
    stored_local_profile,
)

runner = CliRunner()
pytestmark = pytest.mark.inproc
_FIXTURES = (
    signed_local_token,
    stored_local_profile,
)


_LOOPBACK = "127.0.0.1:1"
_PLATFORM_BOUND = "platform-bound and cannot execute a graph"
_LOCAL_INPUT_REQUIRED = "needs a project-qualified graph id and exactly one tenant"


_LOCAL_CREDENTIAL_REMOTE_TARGET = "Local mint credentials cannot be used against a remote Brain endpoint"


def _unchanged(_monkeypatch: pytest.MonkeyPatch, _config_dir: Path) -> list[str]:
    return []


def _platform_bearer() -> str:
    from contextunity.core.operator_auth import mint_local_operator_token

    return mint_local_operator_token(platform_secret=SECRET)[0]


def _platform_bearer_in_cu_token(monkeypatch: pytest.MonkeyPatch, _config_dir: Path) -> list[str]:
    monkeypatch.setenv("CU_TOKEN", _platform_bearer())
    return []


def _platform_bearer_as_token_option(_monkeypatch: pytest.MonkeyPatch, config_dir: Path) -> list[str]:
    token_file = config_dir / "operator.token"
    _ = token_file.write_text(_platform_bearer(), encoding="utf-8")
    return ["--token-file", str(token_file)]


def _legacy_project_secret_alias_only(monkeypatch: pytest.MonkeyPatch, _config_dir: Path) -> list[str]:
    from contextunity.cli.config import reset_cli_config
    from contextunity.core.config import reset_core_config

    monkeypatch.setenv("CU_PLATFORM_SECRET", "")
    monkeypatch.setenv("CU_PROJECT_SECRET", SECRET)
    reset_cli_config()
    reset_core_config()
    return []


def _tenant_scoped_profile(_monkeypatch: pytest.MonkeyPatch, _config_dir: Path) -> list[str]:
    from contextunity.cli.commands.local_auth import run_local_auth_login

    _ = run_local_auth_login(tenants=("cli-platform",), profile="local")
    return []


def _cli_config(text: str) -> Callable[[pytest.MonkeyPatch, Path], list[str]]:
    def write(_monkeypatch: pytest.MonkeyPatch, config_dir: Path) -> list[str]:
        _ = (config_dir / "contextunity.yml").write_text(text, encoding="utf-8")
        return []

    return write


class TestAgentCommands:
    @pytest.mark.parametrize("scoped", [False, True], ids=["local-platform-admin", "local-scoped"])
    def test_agent_run_rejects_platform_bound_operator_before_any_router_call(
        self, scoped: bool, signed_local_token: str, stored_local_profile: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Both CLI-minted local profiles are PlatformBound, so no RouterClient is ever built."""
        from contextunity.cli.client import CLIClient
        from contextunity.cli.main import app
        from contextunity.core.operator_auth import mint_local_operator_token

        bearer = signed_local_token
        if scoped:
            bearer, _token, _exp = mint_local_operator_token(platform_secret=SECRET, allowed_tenants=("cli-platform",))
        monkeypatch.setenv("CU_TOKEN", bearer)
        router_clients: list[object] = []

        def _record_router_client(client: CLIClient) -> None:
            router_clients.append(client)

        monkeypatch.setattr(CLIClient, "router", _record_router_client)

        result = runner.invoke(app, ["agent", "run", "cli-test-project:coder", "--url", "127.0.0.1:1"])

        assert result.exit_code == 1
        assert isinstance(result.exception, SystemExit), repr(result.exception)
        assert "platform-bound and cannot execute a graph" in result.output
        assert "--token-file or CU_TOKEN" in result.output
        assert re.search(r"--token(?!-file)\b", result.output) is None
        assert "Traceback" not in result.output
        assert router_clients == []

    @pytest.mark.parametrize(
        ("arrange", "graph", "tenant", "url", "expected"),
        [
            pytest.param(
                _platform_bearer_in_cu_token, GRAPH, "cli-platform", _LOOPBACK, _PLATFORM_BOUND, id="CU_TOKEN"
            ),
            pytest.param(
                _platform_bearer_as_token_option, GRAPH, "cli-platform", _LOOPBACK, _PLATFORM_BOUND, id="--token"
            ),
            pytest.param(_unchanged, GRAPH, "cli-platform", f"remote:{_LOOPBACK}", _PLATFORM_BOUND, id="remote-target"),
            pytest.param(
                _unchanged,
                GRAPH,
                "cli-platform",
                "router.prod.example:50050",
                _LOCAL_CREDENTIAL_REMOTE_TARGET,
                id="non-loopback-router",
            ),
            pytest.param(
                _tenant_scoped_profile, GRAPH, "cli-platform", _LOOPBACK, _PLATFORM_BOUND, id="scoped-profile"
            ),
            pytest.param(
                _cli_config("shield:\n  enabled: true\n  url: localhost:50054\n"),
                GRAPH,
                "cli-platform",
                _LOOPBACK,
                _PLATFORM_BOUND,
                id="local-shield-posture",
            ),
            pytest.param(
                _cli_config("cli:\n  default_target: stack:prod\n"),
                GRAPH,
                "cli-platform",
                _LOOPBACK,
                _PLATFORM_BOUND,
                id="production-posture",
            ),
            pytest.param(_unchanged, GRAPH, None, _LOOPBACK, _LOCAL_INPUT_REQUIRED, id="missing-tenant"),
            pytest.param(
                _legacy_project_secret_alias_only, GRAPH, "cli-platform", _LOOPBACK, _PLATFORM_BOUND, id="alias-root"
            ),
            pytest.param(_unchanged, ":coder", "cli-platform", _LOOPBACK, _LOCAL_INPUT_REQUIRED, id="empty-project"),
            pytest.param(_unchanged, "coder", "cli-platform", _LOOPBACK, _LOCAL_INPUT_REQUIRED, id="bare-graph-name"),
            pytest.param(
                _unchanged, "cli-test-project:", "cli-platform", _LOOPBACK, _LOCAL_INPUT_REQUIRED, id="empty-graph"
            ),
            pytest.param(
                _unchanged, "project::coder", "cli-platform", _LOOPBACK, _LOCAL_INPUT_REQUIRED, id="empty-middle"
            ),
        ],
    )
    def test_agent_run_refuses_local_execution_before_any_router_call(
        self,
        arrange: Callable[[pytest.MonkeyPatch, Path], list[str]],
        graph: str,
        tenant: str | None,
        url: str,
        expected: str,
        stored_local_profile: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Outside the local admission rule the stored platform credential is never exchanged."""
        from contextunity.cli.client import CLIClient
        from contextunity.cli.main import app
        from contextunity.core.signing import get_signing_backend

        extra_argv = arrange(monkeypatch, stored_local_profile)
        process_backend = get_signing_backend()
        router_clients: list[object] = []

        def _record_router_client(client: CLIClient) -> None:
            router_clients.append(client)

        monkeypatch.setattr(CLIClient, "router", _record_router_client)
        tenant_argv = ["--tenant", tenant] if tenant is not None else []

        result = runner.invoke(app, ["agent", "run", graph, *tenant_argv, "--url", url, *extra_argv])

        assert result.exit_code == 1, result.output
        assert isinstance(result.exception, SystemExit), repr(result.exception)
        assert expected in result.output
        assert "Traceback" not in result.output
        assert router_clients == []
        assert get_signing_backend() is process_backend
