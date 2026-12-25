"""`contextunity tenant` and `memory synapses` — real end-to-end proof.

Mirrors test_blackboard_smoke_command.py's approach: a real in-process Brain
gRPC server (permission interceptor included), a real signed operator token,
real `CliRunner` invocation of the actual Typer commands — no mocks.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict
from typer.testing import CliRunner

from tests.integration_inproc.cli_platform_support import (
    brain_grpc_addr,
    scoped_bearer,
    signed_local_token,
    stored_local_profile,
)

runner = CliRunner()
pytestmark = pytest.mark.inproc
_FIXTURES = (
    brain_grpc_addr,
    signed_local_token,
    stored_local_profile,
)


_SYNAPSES_GATE_DEFECT = pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="DEF-009: the synapses command group does not render disabled Brain feature gates",
)


def _synapses_json(brain_addr: str, *argv: str) -> JsonDict:
    """Run one ``memory synapses`` command that must succeed and return its JSON output."""
    from contextunity.cli.main import app

    result = runner.invoke(app, ["memory", "synapses", *argv, "--url", brain_addr, "--json"])
    assert result.exit_code == 0, result.output
    return as_json_dict(json_loads(result.output))


class TestTenantCommands:
    def test_tenant_list_and_stats(
        self,
        brain_grpc_addr: str,
        signed_local_token: str,
        stored_local_profile: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        from contextunity.cli.main import app

        monkeypatch.setenv("CU_TOKEN", signed_local_token)

        result = runner.invoke(app, ["tenant", "list", "--url", brain_grpc_addr, "--json"])
        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert "tenants" in payload

        result = runner.invoke(app, ["tenant", "stats", "--tenant", "cli-platform", "--url", brain_grpc_addr, "--json"])
        assert result.exit_code == 0, result.output
        stats = json.loads(result.output)
        assert stats["tenant"] == "cli-platform"
        assert "analytics" in stats
        assert "memory" in stats


@pytest.mark.parametrize("brain_grpc_addr", [False], indirect=True, ids=["default-off-gates"])
@pytest.mark.parametrize(
    ("command", "yaml_key", "env_var"),
    [
        pytest.param(
            ("memory", "synapses", "query"),
            "synapses.enabled",
            "CU_BRAIN_SYNAPSES_ENABLED",
            id="query",
            marks=_SYNAPSES_GATE_DEFECT,
        ),
        pytest.param(
            ("memory", "synapses", "record", "--agent-id", "agent-cli", "--action-type", "tool_call"),
            "synapses.enabled",
            "CU_BRAIN_SYNAPSES_ENABLED",
            id="record",
            marks=_SYNAPSES_GATE_DEFECT,
        ),
        pytest.param(("debug", "cases"), "udb.enabled", "CU_BRAIN_UDB_ENABLED", id="debug-cases"),
    ],
)
def test_default_off_brain_feature_exits_with_config_remedy(
    command: tuple[str, ...],
    yaml_key: str,
    env_var: str,
    brain_grpc_addr: str,
    signed_local_token: str,
    stored_local_profile: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Brain feature that ships disabled yields the exact key to set, not a traceback."""
    from contextunity.cli.main import app

    _ = signed_local_token
    monkeypatch.setenv(
        "CU_TOKEN",
        scoped_bearer(
            permissions=("memory:read", "memory:write", "trace:read", "admin:read"),
            allowed_tenants=("cli-platform",),
        ),
    )

    result = runner.invoke(app, [*command, "--tenant", "cli-platform", "--url", brain_grpc_addr])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert f"`{yaml_key}: true` in brain.yml under CU_CONFIG_DIR" in result.output
    assert f"{env_var}=true" in result.output
    assert "restart Brain" in result.output
    assert "Traceback" not in result.output


class TestMemorySynapseCommands:
    def test_record_query_update_round_trip(
        self,
        brain_grpc_addr: str,
        signed_local_token: str,
        stored_local_profile: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        """Uses a single-tenant scoped token (not the platform-admin one): update-q
        has no ``--tenant`` override and resolves ownership from the token's
        ``allowed_tenants``, which an empty-tenants admin:all token can't satisfy.
        """
        monkeypatch.setenv(
            "CU_TOKEN", scoped_bearer(permissions=("memory:read", "memory:write"), allowed_tenants=("cli-platform",))
        )

        recorded = _synapses_json(
            brain_grpc_addr,
            "record",
            "--agent-id",
            "agent-cli",
            "--action-type",
            "tool_call",
            "--tenant",
            "cli-platform",
        )
        synapse_id = recorded["id"]
        assert isinstance(synapse_id, str) and synapse_id

        queried = _synapses_json(brain_grpc_addr, "query", "--tenant", "cli-platform", "--min-q", "0")
        assert any(row["id"] == synapse_id for row in as_json_dict_list(queried["synapses"]))

        update = ("update-q", "--synapse-id", synapse_id, "--q-action", "0.9", "--event-id", "cli-test-event")
        updated = _synapses_json(brain_grpc_addr, *update)
        assert updated["q_action"] == 0.9

    def test_record_rejects_spoofed_tenant(
        self,
        brain_grpc_addr: str,
        signed_local_token: str,
        stored_local_profile: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        """A token scoped to one tenant cannot write a Synapse under another."""
        from contextunity.cli.main import app

        own_tenant_bearer = scoped_bearer(
            permissions=("memory:read", "memory:write"),
            allowed_tenants=("cli-platform",),
        )
        monkeypatch.setenv("CU_TOKEN", own_tenant_bearer)

        result = runner.invoke(
            app,
            [
                "memory",
                "synapses",
                "record",
                "--agent-id",
                "agent-cli",
                "--action-type",
                "tool_call",
                "--tenant",
                "someone-elses-tenant",
                "--url",
                brain_grpc_addr,
                "--json",
            ],
        )

        assert result.exit_code != 0
