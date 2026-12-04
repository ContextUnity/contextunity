"""`contextunity tenant`/`agent`/`memory synapses` — real end-to-end proof.

Mirrors test_blackboard_smoke_command.py's approach: a real in-process Brain
gRPC server (permission interceptor included), a real signed operator token,
real `CliRunner` invocation of the actual Typer commands — no mocks.

`agent run` reaches the production DispatcherService and fails closed for an
unregistered graph. Router's integration owner separately proves successful
registered-agent execution and its external runtime dependencies.
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core.sdk.payload import get_str
from typer.testing import CliRunner

runner = CliRunner()
pytestmark = pytest.mark.inproc


@pytest.fixture
def brain_grpc_addr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> Iterator[str]:
    """Real in-process Brain gRPC server; Synapses and UDB are enabled unless parametrized ``False``."""
    from contextunity.brain.core.config import BrainConfig
    from contextunity.brain.core.config import reset_core_config as reset_brain_config

    gates = "true" if getattr(request, "param", True) else "false"
    monkeypatch.setenv("CU_BRAIN_SYNAPSES_ENABLED", gates)
    monkeypatch.setenv("CU_BRAIN_UDB_ENABLED", gates)
    reset_brain_config()

    server_port: list[int] = []
    ready = threading.Event()
    stop_loop = threading.Event()

    def _run_server() -> None:
        from contextunity.brain.service.brain_service import BrainService
        from contextunity.brain.service.interceptors import BrainPermissionInterceptor
        from contextunity.brain.storage.sqlite import SqliteBrainStore
        from contextunity.core import brain_pb2_grpc
        from contextunity.core.config.models import RedisConfig, SharedSecurityConfig

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def _serve() -> None:
            storage = SqliteBrainStore(db_path=str(tmp_path / "cli-platform-surface.sqlite3"), vector_dim=8)
            servicer = BrainService(storage=storage)
            server = grpc.aio.server(
                interceptors=[
                    BrainPermissionInterceptor(
                        shield_url="",
                        config=BrainConfig(
                            local_mode=True,
                            redis=RedisConfig(enabled=False),
                            security=SharedSecurityConfig(platform_secret="cli-platform-secret"),
                        ),
                    )
                ]
            )
            brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            server_port.append(port)
            ready.set()
            while not stop_loop.is_set():
                await asyncio.sleep(0.05)
            await server.stop(2.0)

        try:
            loop.run_until_complete(_serve())
        finally:
            asyncio.set_event_loop(None)
            loop.close()

    thread = threading.Thread(target=_run_server, daemon=True)
    thread_started = False
    try:
        thread.start()
        thread_started = True
        assert ready.wait(timeout=2.0), "Brain gRPC server did not become ready"
        yield f"127.0.0.1:{server_port[0]}"
    finally:
        stop_loop.set()
        try:
            if thread_started:
                thread.join(timeout=2.0)
                assert not thread.is_alive(), "Brain gRPC server did not stop before its deadline"
        finally:
            reset_brain_config()


@pytest.fixture
def router_grpc_addr(brain_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Production Router composition registered through its public gRPC contract."""
    server_port: list[int] = []
    ready = threading.Event()
    stop_loop = threading.Event()

    from contextunity.core.config import reset_core_config

    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    reset_core_config()
    from contextunity.core.config import get_core_config
    from contextunity.core.config.models import RedisConfig

    monkeypatch.setattr(get_core_config(), "local_mode", True)
    monkeypatch.setattr(get_core_config(), "redis", RedisConfig(enabled=False))

    def _run_server() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def _serve() -> None:
            from contextunity.core.config.models import SharedSecurityConfig

            security = SharedSecurityConfig(platform_secret="cli-platform-secret")
            from contextunity.router.core.config import RouterConfig

            config = RouterConfig(
                local_mode=True,
                redis=RedisConfig(enabled=False),
                security=security,
            )
            from contextunity.router.service.interceptors import RouterPermissionInterceptor

            server = grpc.aio.server(interceptors=[RouterPermissionInterceptor(shield_url="", config=config)])
            from contextunity.router.service.dispatcher_service import DispatcherService

            dispatcher = DispatcherService()
            from contextunity.core import router_pb2_grpc

            router_pb2_grpc.add_RouterServiceServicer_to_server(dispatcher, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            server_port.append(port)
            ready.set()
            while not stop_loop.is_set():
                await asyncio.sleep(0.05)
            await server.stop(2.0)

        try:
            loop.run_until_complete(_serve())
        finally:
            asyncio.set_event_loop(None)
            loop.close()

    thread = threading.Thread(target=_run_server, daemon=True)
    thread.start()
    assert ready.wait(timeout=2.0), "Router gRPC server did not become ready"

    async def _register_graph() -> None:
        from contextunity.core import ContextUnit, contextunit_pb2, router_pb2_grpc
        from contextunity.core.signing import HmacBackend
        from contextunity.core.token_utils import create_grpc_metadata_with_token
        from contextunity.core.tokens import ProjectBound, TokenBuilder

        registration_token = TokenBuilder().mint_root(
            user_ctx={},
            permissions=("tools:register:cli-test-project",),
            project_binding=ProjectBound("cli-test-project"),
            allowed_tenants=("cli-platform",),
            ttl_s=3600.0,
        )
        channel = grpc.aio.insecure_channel(f"127.0.0.1:{server_port[0]}")
        try:
            stub = router_pb2_grpc.RouterServiceStub(channel)
            bundle = {
                "project_id": "cli-test-project",
                "allowed_tenants": ["cli-platform"],
                "default_graph": "coder",
                "graph": {
                    "coder": {
                        "nodes": [
                            {
                                "name": "extract",
                                "type": "tool",
                                "tool_binding": "router_extract_query",
                                "config": {"output_mode": "direct"},
                            }
                        ],
                        "edges": [
                            {"from_node": "__start__", "to_node": "extract"},
                            {"from_node": "extract", "to_node": "__end__"},
                        ],
                    }
                },
                "policy": {},
            }
            response = await stub.RegisterManifest(
                ContextUnit(payload={"bundle": bundle}).to_protobuf(contextunit_pb2),
                metadata=create_grpc_metadata_with_token(
                    registration_token,
                    backend=HmacBackend("cli-test-project", "cli-platform-secret"),
                ),
            )
            assert ContextUnit.from_protobuf(response).payload["status"] == "ok"
        finally:
            await channel.close()

    asyncio.run(_register_graph())
    try:
        yield f"127.0.0.1:{server_port[0]}"
    finally:
        stop_loop.set()
        thread.join(timeout=2.0)
        assert not thread.is_alive(), "Router gRPC server did not stop before its deadline"


@pytest.fixture
def signed_local_token(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Real, HMAC-signed local platform-admin operator token string."""
    from contextunity.core.config import reset_core_config
    from contextunity.core.operator_auth import mint_local_operator_token
    from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend

    secret = "cli-platform-secret"
    monkeypatch.setenv("CU_PLATFORM_SECRET", secret)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    reset_core_config()
    from contextunity.core.config import get_core_config
    from contextunity.core.config.models import RedisConfig

    monkeypatch.setattr(get_core_config(), "local_mode", True)
    monkeypatch.setattr(get_core_config(), "redis", RedisConfig(enabled=False))
    set_signing_backend(HmacBackend("platform", secret))
    bearer, _token, _exp = mint_local_operator_token(platform_secret=secret)
    yield bearer
    reset_signing_backend()
    reset_core_config()


@pytest.fixture
def stored_local_profile(signed_local_token: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A `local` platform-admin profile from the production login seam; yields the isolated CU_CONFIG_DIR."""
    from contextunity.cli.commands.local_auth import run_local_auth_login
    from contextunity.cli.config import reset_cli_config

    _ = signed_local_token
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "credentials.json"))
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_OPERATOR_PROFILE", raising=False)
    monkeypatch.delenv("CU_PROFILE", raising=False)
    reset_cli_config()
    _ = run_local_auth_login(profile="local")
    yield config_dir
    reset_cli_config()


_GRAPH = "cli-test-project:coder"
_LOOPBACK = "127.0.0.1:1"
_PLATFORM_BOUND = "platform-bound and cannot execute a graph"
_LOCAL_INPUT_REQUIRED = "needs a project-qualified graph id and exactly one tenant"


def _unchanged(_monkeypatch: pytest.MonkeyPatch, _config_dir: Path) -> list[str]:
    return []


def _platform_bearer() -> str:
    from contextunity.core.operator_auth import mint_local_operator_token

    return mint_local_operator_token(platform_secret="cli-platform-secret")[0]


def _platform_bearer_in_cu_token(monkeypatch: pytest.MonkeyPatch, _config_dir: Path) -> list[str]:
    monkeypatch.setenv("CU_TOKEN", _platform_bearer())
    return []


def _platform_bearer_as_token_option(_monkeypatch: pytest.MonkeyPatch, _config_dir: Path) -> list[str]:
    return ["--token", _platform_bearer()]


def _legacy_project_secret_alias_only(monkeypatch: pytest.MonkeyPatch, _config_dir: Path) -> list[str]:
    from contextunity.cli.config import reset_cli_config
    from contextunity.core.config import reset_core_config

    monkeypatch.setenv("CU_PLATFORM_SECRET", "")
    monkeypatch.setenv("CU_PROJECT_SECRET", "cli-platform-secret")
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


def _scoped_bearer(
    *,
    permissions: tuple[str, ...],
    allowed_tenants: tuple[str, ...],
    project_id: str | None = None,
    user_id: str | None = None,
) -> str:
    """Mint a non-admin bearer scoped to specific permissions/tenants.

    Requires ``signed_local_token`` (or an equivalent fixture) to have
    already installed the process-global HMAC signing backend this uses.
    """
    from contextunity.core.signing import HmacBackend
    from contextunity.core.token_utils import serialize_token
    from contextunity.core.tokens import PlatformBound, ProjectBound, TokenBuilder

    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        allowed_tenants=allowed_tenants,
        project_binding=ProjectBound(project_id) if project_id is not None else PlatformBound(),
        user_id=user_id,
        ttl_s=3600.0,
    )
    return serialize_token(token, backend=HmacBackend(project_id or "platform", "cli-platform-secret"))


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


class TestAgentCommands:
    def test_agent_run_round_trip(
        self, router_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch
    ):
        from contextunity.cli.main import app

        monkeypatch.setenv(
            "CU_TOKEN",
            _scoped_bearer(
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

        result = runner.invoke(
            app,
            [
                "agent",
                "run",
                "cli-test-project:coder",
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
        dynamic = payload["dynamic"]
        assert dynamic["intent"] == "rag"
        assert dynamic["should_retrieve"] is False

    def test_agent_run_rejects_unregistered_graph(
        self, router_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.cli.main import app
        from contextunity.core.exceptions import PlatformServiceError

        monkeypatch.setenv(
            "CU_TOKEN",
            _scoped_bearer(
                permissions=("router:execute",),
                allowed_tenants=("cli-platform",),
                project_id="cli-test-project",
                user_id="cli-user",
            ),
        )

        result = runner.invoke(
            app,
            [
                "agent",
                "run",
                "cli-test-project:missing-agent",
                "--tenant",
                "cli-platform",
                "--input",
                "summarize fixture",
                "--url",
                router_grpc_addr,
                "--json",
            ],
        )

        assert result.exit_code != 0
        assert isinstance(result.exception, PlatformServiceError)
        assert str(result.exception) == (
            "Router ExecuteAgent failed (FAILED_PRECONDITION): [CONFIGURATION_ERROR] "
            "Graph 'missing-agent' not registered in multi-graph map for 'cli-test-project'"
        )

    @pytest.mark.parametrize("scoped", [False, True], ids=["local-platform-admin", "local-scoped"])
    def test_agent_run_rejects_platform_bound_operator_before_any_router_call(
        self, scoped: bool, signed_local_token: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Both CLI-minted local profiles are PlatformBound, so no RouterClient is ever built."""
        from contextunity.cli.client import CLIClient
        from contextunity.cli.main import app
        from contextunity.core.operator_auth import mint_local_operator_token

        bearer = signed_local_token
        if scoped:
            bearer, _token, _exp = mint_local_operator_token(
                platform_secret="cli-platform-secret", allowed_tenants=("cli-platform",)
            )
        monkeypatch.setenv("CU_TOKEN", bearer)
        router_clients: list[object] = []

        def _record_router_client(client: CLIClient) -> None:
            router_clients.append(client)

        monkeypatch.setattr(CLIClient, "router", _record_router_client)

        result = runner.invoke(app, ["agent", "run", "cli-test-project:coder", "--url", "127.0.0.1:1"])

        assert result.exit_code == 1
        assert isinstance(result.exception, SystemExit), repr(result.exception)
        assert "platform-bound and cannot execute a graph" in result.output
        assert "--token or CU_TOKEN" in result.output
        assert "Traceback" not in result.output
        assert router_clients == []

    def test_agent_run_executes_from_the_stored_local_platform_profile(
        self, router_grpc_addr: str, stored_local_profile: Path
    ) -> None:
        """The stored local platform-admin profile alone runs a registered graph on a loopback Router."""
        from contextunity.cli.main import app
        from contextunity.core.signing import get_signing_backend

        process_backend = get_signing_backend()

        result = runner.invoke(
            app,
            [
                "agent",
                "run",
                "cli-test-project:coder",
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
        self, bearer_project: str, bearer_tenant: str, router_grpc_addr: str, stored_local_profile: Path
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

        result = runner.invoke(app, ["agent", "run", _GRAPH, "--url", router_grpc_addr, "--token", bearer, "--json"])

        assert result.exit_code != 0
        assert isinstance(result.exception, PlatformServiceError), repr(result.exception)
        assert str(result.exception) == (
            "Router ExecuteAgent failed (PERMISSION_DENIED): [SECURITY_ERROR] Security request denied"
        )

    @pytest.mark.parametrize(
        ("arrange", "graph", "tenant", "url", "expected"),
        [
            pytest.param(
                _platform_bearer_in_cu_token, _GRAPH, "cli-platform", _LOOPBACK, _PLATFORM_BOUND, id="CU_TOKEN"
            ),
            pytest.param(
                _platform_bearer_as_token_option, _GRAPH, "cli-platform", _LOOPBACK, _PLATFORM_BOUND, id="--token"
            ),
            pytest.param(
                _unchanged, _GRAPH, "cli-platform", f"remote:{_LOOPBACK}", _PLATFORM_BOUND, id="remote-target"
            ),
            pytest.param(
                _unchanged,
                _GRAPH,
                "cli-platform",
                "router.prod.example:50050",
                _PLATFORM_BOUND,
                id="non-loopback-router",
            ),
            pytest.param(
                _tenant_scoped_profile, _GRAPH, "cli-platform", _LOOPBACK, _PLATFORM_BOUND, id="scoped-profile"
            ),
            pytest.param(
                _cli_config("shield:\n  enabled: true\n  url: localhost:50054\n"),
                _GRAPH,
                "cli-platform",
                _LOOPBACK,
                _PLATFORM_BOUND,
                id="local-shield-posture",
            ),
            pytest.param(
                _cli_config("cli:\n  default_target: stack:prod\n"),
                _GRAPH,
                "cli-platform",
                _LOOPBACK,
                _PLATFORM_BOUND,
                id="production-posture",
            ),
            pytest.param(_unchanged, _GRAPH, None, _LOOPBACK, _LOCAL_INPUT_REQUIRED, id="missing-tenant"),
            pytest.param(
                _legacy_project_secret_alias_only, _GRAPH, "cli-platform", _LOOPBACK, _PLATFORM_BOUND, id="alias-root"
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

    def test_agent_traces(self, brain_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch):
        from contextunity.cli.main import app

        monkeypatch.setenv("CU_TOKEN", signed_local_token)

        result = runner.invoke(app, ["agent", "traces", "--tenant", "cli-platform", "--url", brain_grpc_addr, "--json"])

        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert "traces" in payload


class TestDebugCommands:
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
            project_id="test-project",
            user_id="debug-user",
        )

        async def _seed() -> tuple[str, str]:
            from tests.integration_inproc.trace_terminal_harness import terminal_trace

            client = CLIClient(
                tenant="cli-platform",
                url=brain_grpc_addr,
                token=bearer,
            ).brain()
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


@pytest.mark.parametrize("brain_grpc_addr", [False], indirect=True, ids=["default-off-gates"])
@pytest.mark.parametrize(
    ("command", "yaml_key", "env_var"),
    [
        pytest.param(("memory", "synapses", "query"), "synapses.enabled", "CU_BRAIN_SYNAPSES_ENABLED", id="query"),
        pytest.param(
            ("memory", "synapses", "record", "--agent-id", "agent-cli", "--action-type", "tool_call"),
            "synapses.enabled",
            "CU_BRAIN_SYNAPSES_ENABLED",
            id="record",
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
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Brain feature that ships disabled yields the exact key to set, not a traceback."""
    from contextunity.cli.main import app

    _ = signed_local_token
    monkeypatch.setenv(
        "CU_TOKEN",
        _scoped_bearer(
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
        assert updated["q_action"] == 0.9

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
