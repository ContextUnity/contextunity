"""`contextunity agent traces`/`trace` and `debug cases`/`case` against a real Brain."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.cli.client import CLIClient
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from contextunity.core.parsing import json_loads
from contextunity.core.sdk.payload import get_str
from contextunity.core.types import JsonDict
from contextunity.core.udb import FaultOccurrence, UdbComparisonKey
from typer.testing import CliRunner

from tests.integration_inproc.cli_platform_support import (
    brain_grpc_addr,
    scoped_bearer,
    signed_local_token,
    stored_local_profile,
)
from tests.integration_inproc.trace_terminal_harness import terminal_trace

runner = CliRunner()
pytestmark = pytest.mark.inproc
_FIXTURES = (
    brain_grpc_addr,
    signed_local_token,
    stored_local_profile,
)


async def _seed_case(brain_addr: str, bearer: str) -> tuple[str, str]:
    """One terminal trace and one fault occurrence linked to it; return (case id, trace id)."""
    client = CLIClient(tenant="cli-platform", url=brain_addr, token=bearer).brain()
    try:
        stored = await client.finalize_execution_trace(
            terminal_trace=terminal_trace(
                tenant_id="cli-platform",
                user_id="debug-user",
                status="succeeded",
                agent_id="debug-cli",
                session_id="debug-cli-session",
                graph_name="debug-cli-graph",
            )
        )
        trace_id = UUID(get_str(stored, "trace_id"))
        case = await client.report_fault_occurrence(
            FaultOccurrence(
                occurrence_id=uuid4(),
                tenant_id="cli-platform",
                producer_id="cli:test",
                idempotency_key=f"cli:{uuid4()}",
                fingerprint_version="contextunity.udb-fingerprint/v1",
                fingerprint="c" * 64,
                fault_class="upstream_fault",
                operation_kind="brain_search",
                fault_code="brain.search.unavailable",
                comparison_key=UdbComparisonKey(
                    tenant_id="cli-platform",
                    operation_kind="brain_search",
                    capability_class="brain:search",
                ),
                trace_id=trace_id,
                occurred_at=datetime(2026, 7, 20, 10, 15, tzinfo=UTC),
            )
        )
        return str(case.case_id), str(trace_id)
    finally:
        await client.channel.close()


def _cli_json(brain_addr: str, *argv: str) -> tuple[JsonDict, str]:
    """Run one command for ``cli-platform`` that must succeed; return its JSON and raw output."""
    from contextunity.cli.main import app

    result = runner.invoke(app, [*argv, "--tenant", "cli-platform", "--url", brain_addr, "--json"])
    assert result.exit_code == 0, result.output
    return as_json_dict(json_loads(result.output)), result.output


_TRACE_FIELDS = {
    *("id", "tenant_id", "agent_id", "graph_name"),
    *("graph_run_id", "timing_ms", "terminal_status", "created_at"),
}


class TestAgentCommands:
    def test_agent_traces(
        self,
        brain_grpc_addr: str,
        signed_local_token: str,
        stored_local_profile: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        from contextunity.cli.main import app

        monkeypatch.setenv("CU_TOKEN", signed_local_token)

        result = runner.invoke(app, ["agent", "traces", "--tenant", "cli-platform", "--url", brain_grpc_addr, "--json"])

        assert result.exit_code == 0, result.output
        payload = as_json_dict(json_loads(result.output))
        assert "traces" in payload


class TestDebugCommands:
    def test_debug_cases_and_detail_use_real_brain_contract(
        self,
        brain_grpc_addr: str,
        signed_local_token: str,
        stored_local_profile: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from contextunity.cli.main import app

        permissions = ("trace:read", "trace:write", "admin:read")
        bearer = scoped_bearer(
            permissions=permissions, allowed_tenants=("cli-platform",), project_id="test-project", user_id="debug-user"
        )
        case_id, trace_ref = asyncio.run(_seed_case(brain_grpc_addr, bearer))
        monkeypatch.setenv("CU_TOKEN", bearer)

        listed, _ = _cli_json(brain_grpc_addr, "debug", "cases", "--trace-id", trace_ref)
        assert [item["case_id"] for item in as_json_dict_list(listed["cases"])] == [case_id]

        detail, _ = _cli_json(brain_grpc_addr, "debug", "case", case_id, "--history-limit", "10")
        assert as_json_dict(detail["case"])["case_id"] == case_id
        assert as_json_dict_list(detail["occurrences"])[0]["trace_id"] == trace_ref

        trace_list, output = _cli_json(brain_grpc_addr, "agent", "traces")
        assert set(as_json_dict_list(trace_list["traces"])[0]) == _TRACE_FIELDS
        assert "must-not-render" not in output
        assert "debug-cli-session" not in output

        trace, output = _cli_json(brain_grpc_addr, "agent", "trace", trace_ref)
        assert trace["id"] == trace_ref
        assert trace["tenant_id"] == "cli-platform"
        assert set(trace) == _TRACE_FIELDS
        assert "must-not-render" not in output
        assert "debug-cli-session" not in output

        denied = runner.invoke(app, ["debug", "cases", "--tenant", "other-tenant", "--url", brain_grpc_addr, "--json"])
        assert denied.exit_code != 0
        assert case_id not in denied.output
