"""`contextunity tenant`/`agent`/`memory synapses` — real end-to-end proof.

Mirrors test_blackboard_smoke_command.py's approach: a real in-process Brain
gRPC server (permission interceptor included), a real signed operator token,
real `CliRunner` invocation of the actual Typer commands — no mocks.

`agent run` talks to a minimal real RouterService stub instead of the full
DispatcherService: proving graph resolution and Shield integration end-to-end
is Router's own test suite's job, not the CLI's — the CLI only needs to prove
its argument parsing, token resolution, and RouterClient wiring work over a
real gRPC round trip.
"""

from __future__ import annotations

import ast
import asyncio
import json
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import grpc
import pytest
from typer.testing import CliRunner

runner = CliRunner()


async def _async_false(self: object, token: object) -> bool:
    return False


@pytest.fixture
def brain_grpc_addr(tmp_path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Real in-process Brain gRPC server with the synapses feature flag enabled."""
    from contextunity.brain.core.config import reset_core_config as reset_brain_config

    monkeypatch.setenv("CU_BRAIN_SYNAPSES_ENABLED", "true")
    monkeypatch.setenv("CU_BRAIN_UDB_ENABLED", "true")
    reset_brain_config()

    server_port: list[int] = []
    ready = threading.Event()
    stop_loop = threading.Event()

    def _run_server() -> None:
        from contextunity.brain.service.brain_service import BrainService
        from contextunity.brain.service.interceptors import BrainPermissionInterceptor
        from contextunity.brain.storage.sqlite import SqliteBrainStore
        from contextunity.core import brain_pb2_grpc

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def _serve() -> None:
            storage = SqliteBrainStore(db_path=str(tmp_path / "cli-platform-surface.sqlite3"), vector_dim=8)
            servicer = BrainService(storage=storage)
            server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="")])
            brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            server_port.append(port)
            ready.set()
            while not stop_loop.is_set():
                await asyncio.sleep(0.05)
            await server.stop(2.0)

        loop.run_until_complete(_serve())

    thread = threading.Thread(target=_run_server, daemon=True)
    thread.start()
    ready.wait(timeout=10)
    try:
        yield f"127.0.0.1:{server_port[0]}"
    finally:
        stop_loop.set()
        thread.join(timeout=10)
        reset_brain_config()


@pytest.fixture
def router_grpc_addr() -> Iterator[str]:
    """Minimal real RouterService (ExecuteAgent only, no interceptor)."""
    server_port: list[int] = []
    ready = threading.Event()
    stop_loop = threading.Event()

    def _run_server() -> None:
        from contextunity.core import contextunit_pb2, router_pb2_grpc
        from contextunity.core.sdk.contextunit import ContextUnit

        class _StubRouterServicer(router_pb2_grpc.RouterServiceServicer):
            async def ExecuteAgent(self, request, context):  # noqa: N802
                unit = ContextUnit.from_protobuf(request)
                graph_name = unit.payload.get("agent_id")
                response = ContextUnit(
                    payload={
                        "final_output": {"summary": f"ran {graph_name}"},
                        "session_id": "cli-test-session",
                    },
                    provenance=["test:stub_router_servicer"],
                )
                return response.to_protobuf(contextunit_pb2)

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def _serve() -> None:
            server = grpc.aio.server()
            router_pb2_grpc.add_RouterServiceServicer_to_server(_StubRouterServicer(), server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            server_port.append(port)
            ready.set()
            while not stop_loop.is_set():
                await asyncio.sleep(0.05)
            await server.stop(2.0)

        loop.run_until_complete(_serve())

    thread = threading.Thread(target=_run_server, daemon=True)
    thread.start()
    ready.wait(timeout=10)
    try:
        yield f"127.0.0.1:{server_port[0]}"
    finally:
        stop_loop.set()
        thread.join(timeout=10)


@pytest.fixture
def signed_local_token(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Real, HMAC-signed local platform-admin operator token string."""
    from contextunity.core.config import reset_core_config
    from contextunity.core.operator_auth import mint_local_operator_token
    from contextunity.core.security.interceptors import ServicePermissionInterceptor
    from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend

    project_id = "contextunity-local"
    secret = "cli-platform-secret"
    monkeypatch.setenv("CU_PLATFORM_SECRET", secret)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    monkeypatch.setattr(ServicePermissionInterceptor, "_is_token_revoked", _async_false, raising=True)
    reset_core_config()
    set_signing_backend(HmacBackend(project_id, secret))
    bearer, _token, _exp = mint_local_operator_token(platform_secret=secret)
    yield bearer
    reset_signing_backend()
    reset_core_config()


def _scoped_bearer(*, permissions: tuple[str, ...], allowed_tenants: tuple[str, ...]) -> str:
    """Mint a non-admin bearer scoped to specific permissions/tenants.

    Requires ``signed_local_token`` (or an equivalent fixture) to have
    already installed the process-global HMAC signing backend this uses.
    """
    from contextunity.core.signing import get_signing_backend
    from contextunity.core.token_utils import serialize_token
    from contextunity.core.tokens import TokenBuilder

    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        allowed_tenants=allowed_tenants,
        ttl_s=3600.0,
    )
    return serialize_token(token, backend=get_signing_backend())


class TestTenantCommands:
    def test_tenant_list_and_stats(
        self, brain_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch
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

    def test_tenant_list_fails_closed_without_token(
        self, brain_grpc_addr: str, monkeypatch: pytest.MonkeyPatch, tmp_path
    ):
        from contextunity.cli.main import app

        monkeypatch.delenv("CU_TOKEN", raising=False)
        monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
        monkeypatch.delenv("CONTEXTUNITY_CONFIG_DIR", raising=False)
        monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "no-credentials.json"))

        result = runner.invoke(app, ["tenant", "list", "--url", brain_grpc_addr])
        assert result.exit_code != 0


class TestAgentCommands:
    def test_agent_run_round_trip(
        self, router_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch
    ):
        from contextunity.cli.main import app

        monkeypatch.setenv("CU_TOKEN", signed_local_token)

        result = runner.invoke(
            app,
            [
                "agent",
                "run",
                "coder",
                "--tenant",
                "cli-platform",
                "--input",
                "summarize fixture",
                "--url",
                router_grpc_addr,
                "--json",
            ],
        )

        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert payload["final_output"]["summary"] == "ran coder"

    def test_agent_traces(self, brain_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch):
        from contextunity.cli.main import app

        monkeypatch.setenv("CU_TOKEN", signed_local_token)

        result = runner.invoke(app, ["agent", "traces", "--tenant", "cli-platform", "--url", brain_grpc_addr, "--json"])

        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert "traces" in payload


class TestDebugCommands:
    def test_debug_commands_import_no_storage_redis_or_exporter_fallback(self) -> None:
        from contextunity.cli.commands import debug

        source = Path(debug.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported = {
            node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        forbidden_prefixes = (
            "contextunity.brain.storage",
            "redis",
            "opentelemetry",
            "langfuse",
        )
        assert not {module for module in imported if module.startswith(forbidden_prefixes)}

    def test_debug_cases_and_detail_use_real_brain_contract(
        self,
        brain_grpc_addr: str,
        signed_local_token: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from contextunity.cli.client import CLIClient
        from contextunity.cli.main import app
        from contextunity.core.udb import FaultOccurrence, UdbComparisonKey

        bearer = _scoped_bearer(
            permissions=("trace:read", "trace:write", "admin:read"),
            allowed_tenants=("cli-platform",),
        )

        async def _seed() -> tuple[str, str]:
            client = CLIClient(
                tenant="cli-platform",
                url=brain_grpc_addr,
                token=bearer,
            ).brain()
            try:
                stored_trace_id = await client.log_trace(
                    tenant_id="cli-platform",
                    agent_id="debug-cli",
                    session_id="debug-cli-session",
                    graph_name="debug-cli-graph",
                    tool_calls=[{"arguments": "must-not-render"}],
                    security_flags={"private": "must-not-render"},
                    metadata={"secret": "must-not-render"},
                    timing_ms=7,
                )
                trace_id = UUID(stored_trace_id)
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

        case_id, trace_ref = asyncio.run(_seed())
        monkeypatch.setenv("CU_TOKEN", bearer)

        listed = runner.invoke(
            app,
            [
                "debug",
                "cases",
                "--tenant",
                "cli-platform",
                "--url",
                brain_grpc_addr,
                "--trace-id",
                trace_ref,
                "--json",
            ],
        )
        assert listed.exit_code == 0, listed.output
        listed_payload = json.loads(listed.output)
        assert [item["case_id"] for item in listed_payload["cases"]] == [case_id]

        detailed = runner.invoke(
            app,
            [
                "debug",
                "case",
                case_id,
                "--tenant",
                "cli-platform",
                "--url",
                brain_grpc_addr,
                "--history-limit",
                "10",
                "--json",
            ],
        )
        assert detailed.exit_code == 0, detailed.output
        detail_payload = json.loads(detailed.output)
        assert detail_payload["case"]["case_id"] == case_id
        assert detail_payload["occurrences"][0]["trace_id"] == trace_ref

        trace_list = runner.invoke(
            app,
            [
                "agent",
                "traces",
                "--tenant",
                "cli-platform",
                "--url",
                brain_grpc_addr,
                "--json",
            ],
        )
        assert trace_list.exit_code == 0, trace_list.output
        trace_list_payload = json.loads(trace_list.output)
        assert set(trace_list_payload["traces"][0]) == {
            "id",
            "tenant_id",
            "agent_id",
            "graph_name",
            "graph_run_id",
            "timing_ms",
            "terminal_status",
            "created_at",
        }
        assert "must-not-render" not in trace_list.output
        assert "debug-cli-session" not in trace_list.output

        trace = runner.invoke(
            app,
            [
                "agent",
                "trace",
                trace_ref,
                "--tenant",
                "cli-platform",
                "--url",
                brain_grpc_addr,
                "--json",
            ],
        )
        assert trace.exit_code == 0, trace.output
        trace_payload = json.loads(trace.output)
        assert trace_payload["id"] == trace_ref
        assert trace_payload["tenant_id"] == "cli-platform"
        assert set(trace_payload) == {
            "id",
            "tenant_id",
            "agent_id",
            "graph_name",
            "graph_run_id",
            "timing_ms",
            "terminal_status",
            "created_at",
        }
        assert "must-not-render" not in trace.output
        assert "debug-cli-session" not in trace.output

        denied = runner.invoke(
            app,
            [
                "debug",
                "cases",
                "--tenant",
                "other-tenant",
                "--url",
                brain_grpc_addr,
                "--json",
            ],
        )
        assert denied.exit_code != 0
        assert case_id not in denied.output


class TestMemorySynapseCommands:
    def test_record_query_update_round_trip(
        self, brain_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch
    ):
        """Uses a single-tenant scoped token (not the platform-admin one): update-q
        has no ``--tenant`` override and resolves ownership from the token's
        ``allowed_tenants``, which an empty-tenants admin:all token can't satisfy.
        """
        from contextunity.cli.main import app

        monkeypatch.setenv(
            "CU_TOKEN", _scoped_bearer(permissions=("memory:read", "memory:write"), allowed_tenants=("cli-platform",))
        )

        record_result = runner.invoke(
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
                "cli-platform",
                "--url",
                brain_grpc_addr,
                "--json",
            ],
        )
        assert record_result.exit_code == 0, record_result.output
        recorded = json.loads(record_result.output)
        synapse_id = recorded["id"]
        assert synapse_id

        query_result = runner.invoke(
            app,
            [
                "memory",
                "synapses",
                "query",
                "--tenant",
                "cli-platform",
                "--min-q",
                "0",
                "--url",
                brain_grpc_addr,
                "--json",
            ],
        )
        assert query_result.exit_code == 0, query_result.output
        queried = json.loads(query_result.output)
        assert any(row["id"] == synapse_id for row in queried["synapses"])

        update_result = runner.invoke(
            app,
            [
                "memory",
                "synapses",
                "update-q",
                "--synapse-id",
                synapse_id,
                "--q-action",
                "0.9",
                "--event-id",
                "cli-test-event",
                "--url",
                brain_grpc_addr,
                "--json",
            ],
        )
        assert update_result.exit_code == 0, update_result.output
        updated = json.loads(update_result.output)
        assert updated["q_action"] == pytest.approx(0.9)

    def test_record_rejects_spoofed_tenant(
        self, brain_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch
    ):
        """A token scoped to one tenant cannot write a Synapse under another."""
        from contextunity.cli.main import app

        scoped_bearer = _scoped_bearer(
            permissions=("memory:read", "memory:write"),
            allowed_tenants=("cli-platform",),
        )
        monkeypatch.setenv("CU_TOKEN", scoped_bearer)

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
