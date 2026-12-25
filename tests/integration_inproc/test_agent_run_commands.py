"""`contextunity agent run` through the production DispatcherService.

`agent run` fails closed for an unregistered graph. Router's integration owner
separately proves successful registered-agent execution and its external
runtime dependencies.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import Result
from typer.testing import CliRunner

from tests.integration_inproc.cli_platform_support import (
    GRAPH,
    brain_grpc_addr,
    router_grpc_addr,
    scoped_bearer,
    signed_local_token,
    stored_local_profile,
)

runner = CliRunner()
pytestmark = pytest.mark.inproc
_FIXTURES = (
    brain_grpc_addr,
    router_grpc_addr,
    signed_local_token,
    stored_local_profile,
)


def _run_agent(graph: str, router_addr: str) -> Result:
    from contextunity.cli.main import app

    argv = ["agent", "run", graph, "--tenant", "cli-platform", "--input", "summarize fixture"]
    return runner.invoke(app, [*argv, "--url", router_addr, "--json"])


class TestAgentCommands:
    def test_agent_run_round_trip(
        self,
        router_grpc_addr: str,
        signed_local_token: str,
        stored_local_profile: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):

        monkeypatch.setenv(
            "CU_TOKEN",
            scoped_bearer(
                permissions=(
                    "router:execute",
                    "privacy:anonymize",
                    "privacy:check_pii",
                    "privacy:deanonymize",
                    "trace:write",
                ),
                allowed_tenants=("cli-platform",),
                project_id="cli-test-project",
                user_id="cli-user",
            ),
        )

        result = _run_agent("cli-test-project:coder", router_grpc_addr)

        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        dynamic = payload["dynamic"]
        assert dynamic["intent"] == "rag"
        assert dynamic["should_retrieve"] is False

    def test_agent_run_rejects_unregistered_graph(
        self,
        router_grpc_addr: str,
        signed_local_token: str,
        stored_local_profile: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from contextunity.core.exceptions import PlatformServiceError

        monkeypatch.setenv(
            "CU_TOKEN",
            scoped_bearer(
                permissions=("router:execute",),
                allowed_tenants=("cli-platform",),
                project_id="cli-test-project",
                user_id="cli-user",
            ),
        )

        result = _run_agent("cli-test-project:missing-agent", router_grpc_addr)

        assert result.exit_code != 0
        assert isinstance(result.exception, PlatformServiceError)
        assert str(result.exception) == (
            "Router ExecuteAgent failed (FAILED_PRECONDITION): [CONFIGURATION_ERROR] "
            "Graph 'missing-agent' not registered in multi-graph map for 'cli-test-project'"
        )

    def test_agent_run_executes_from_the_stored_local_platform_profile(
        self, router_grpc_addr: str, stored_local_profile: Path
    ) -> None:
        """The stored local platform-admin profile alone runs a registered graph on a loopback Router."""
        from contextunity.core.signing import get_signing_backend

        process_backend = get_signing_backend()

        result = _run_agent("cli-test-project:coder", router_grpc_addr)

        assert result.exit_code == 0, result.output
        dynamic = json.loads(result.output)["dynamic"]
        assert dynamic["intent"] == "rag"
        assert dynamic["should_retrieve"] is False
        assert get_signing_backend() is process_backend

    @pytest.mark.parametrize(
        ("bearer_project", "bearer_tenant"),
        [
            pytest.param("other-project", "cli-platform", id="bearer-bound-to-another-project"),
            pytest.param("cli-test-project", "other-tenant", id="bearer-scoped-to-another-tenant"),
        ],
    )
    def test_router_rejects_a_local_execution_bearer_bound_outside_the_requested_graph(
        self,
        bearer_project: str,
        bearer_tenant: str,
        router_grpc_addr: str,
        stored_local_profile: Path,
        tmp_path: Path,
    ) -> None:
        """A bearer minted for one project and tenant cannot run a graph registered to another."""
        from contextunity.cli.auth import local_execution_signer, mint_local_execution_bearer
        from contextunity.cli.client import CLIClient
        from contextunity.cli.main import app
        from contextunity.core.exceptions import PlatformServiceError

        _ = stored_local_profile
        operator_token, platform_backend = local_execution_signer(
            None, brain_url=CLIClient().resolve_brain_url(), router_url=router_grpc_addr
        )
        bearer = mint_local_execution_bearer(
            operator_token, platform_backend, project_id=bearer_project, tenant_id=bearer_tenant
        )

        token_file = tmp_path / "execution.token"
        _ = token_file.write_text(bearer, encoding="utf-8")
        argv = ["agent", "run", GRAPH, "--url", router_grpc_addr, "--token-file", str(token_file), "--json"]

        result = runner.invoke(app, argv)

        assert result.exit_code != 0
        assert isinstance(result.exception, PlatformServiceError), repr(result.exception)
        assert str(result.exception) == (
            "Router ExecuteAgent failed (PERMISSION_DENIED): [SECURITY_ERROR] Security request denied"
        )
