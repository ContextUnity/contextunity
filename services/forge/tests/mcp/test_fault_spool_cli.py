"""Forge's FaultSpool CLI remains explicitly read-only."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import UUID

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.config import SharedConfig
from contextunity.core.exceptions import ConfigurationError, PlatformServiceError
from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolOperatorRecord,
    FaultSpoolOperatorStatus,
    FaultSpoolStatus,
)
from pytest import MonkeyPatch
from typer.testing import CliRunner

from contextunity.forge.cli.app import app
from contextunity.forge.data.router_fault_spool_client import RouterFaultSpoolClient


class _RecordingReadOnlyClient:
    """Protocol-faithful external client fake for read-only CLI commands."""

    def __init__(
        self,
    ) -> None:
        self.close_calls = 0
        self.requests: list[str] = []

    async def __aenter__(self) -> "_RecordingReadOnlyClient":
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        await self.close()

    async def close(self) -> None:
        self.close_calls += 1

    async def list_records(self, *, limit: int) -> list[FaultSpoolOperatorRecord]:
        self.requests.append("list_records")
        assert limit == 20
        return [
            FaultSpoolOperatorRecord(
                record_id=UUID("00000000-0000-0000-0000-000000000001"),
                delivery_kind="occurrence",
                state="pending",
                attempt_count=1,
                next_attempt_at=datetime(2026, 7, 17, tzinfo=UTC),
                last_error_code="udb.delivery_failed",
            )
        ]

    async def get_status(self) -> FaultSpoolOperatorStatus:
        self.requests.append("get_status")
        return FaultSpoolOperatorStatus(
            enabled=True,
            status=FaultSpoolStatus(
                pending_count=1,
                replayed_count=0,
                poison_count=0,
                discarded_by_policy_count=0,
                oldest_pending_age_seconds=1,
                capacity_state="available",
                last_error_code="udb.delivery_failed",
            ),
        )


class _ReadOnlyClientFactory:
    def __init__(self, client: _RecordingReadOnlyClient) -> None:
        self._client = client

    def __call__(self) -> _RecordingReadOnlyClient:
        return self._client


def _install_read_only_client(
    monkeypatch: MonkeyPatch,
    client: _RecordingReadOnlyClient,
) -> None:
    monkeypatch.setattr(
        "contextunity.forge.data.router_fault_spool_client.RouterFaultSpoolClient",
        _ReadOnlyClientFactory(client),
    )


class _FaultingRouterServicer:
    """Abort both Forge-read RPCs after recording redacted authorization metadata."""

    def __init__(self) -> None:
        self.authorizations: list[str] = []
        self.operations: list[str] = []

    async def GetFaultSpoolStatus(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        del request
        self.operations.append("get_status")
        await self._abort(context)
        raise AssertionError("gRPC abort unexpectedly returned")

    async def ListFaultSpoolRecords(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        del request
        self.operations.append("list_records")
        await self._abort(context)
        raise AssertionError("gRPC abort unexpectedly returned")

    async def _abort(
        self,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> None:
        metadata = context.invocation_metadata()
        authorization = next(
            (value for key, value in (metadata or ()) if key == "authorization"), ""
        )
        self.authorizations.append(authorization)
        await context.abort(grpc.StatusCode.UNAVAILABLE, "upstream unavailable")


@contextmanager
def _faulting_router_server() -> Generator[tuple[str, _FaultingRouterServicer], None, None]:
    """Run the real Router unary transport in a dedicated event-loop thread."""
    ready = threading.Event()
    stop = threading.Event()
    endpoint: list[str] = []
    failures: list[BaseException] = []
    servicer = _FaultingRouterServicer()

    def run() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def serve() -> None:
            server = grpc.aio.server()
            handler = grpc.method_handlers_generic_handler(
                "contextunity.router.RouterService",
                {
                    "GetFaultSpoolStatus": grpc.unary_unary_rpc_method_handler(
                        servicer.GetFaultSpoolStatus,
                        request_deserializer=contextunit_pb2.ContextUnit.FromString,
                        response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
                    ),
                    "ListFaultSpoolRecords": grpc.unary_unary_rpc_method_handler(
                        servicer.ListFaultSpoolRecords,
                        request_deserializer=contextunit_pb2.ContextUnit.FromString,
                        response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
                    ),
                },
            )
            server.add_generic_rpc_handlers((handler,))
            port = server.add_insecure_port("127.0.0.1:0")
            if port == 0:
                raise RuntimeError("test Router server did not bind a local port")
            await server.start()
            endpoint.append(f"127.0.0.1:{port}")
            ready.set()
            await asyncio.to_thread(stop.wait)
            await server.stop(0)

        try:
            loop.run_until_complete(serve())
        except BaseException as error:
            failures.append(error)
            ready.set()
        finally:
            loop.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    if not ready.wait(15):
        raise TimeoutError("test Router server did not start")
    if failures:
        raise failures[0]
    try:
        yield endpoint[0], servicer
    finally:
        stop.set()
        thread.join(15)
        if thread.is_alive():
            raise TimeoutError("test Router server did not stop")
        if failures:
            raise failures[0]


class _CloseCountingRouterFaultSpoolClient:
    """Construct the production client at the local server and count its cleanup."""

    def __init__(self, host: str) -> None:
        self._client = RouterFaultSpoolClient(host=host)
        self.close_calls = 0

    async def __aenter__(self) -> "_CloseCountingRouterFaultSpoolClient":
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        await self.close()

    async def close(self) -> None:
        self.close_calls += 1
        await self._client.close()

    async def get_status(self) -> FaultSpoolOperatorStatus:
        return await self._client.get_status()

    async def list_records(self, *, limit: int) -> list[FaultSpoolOperatorRecord]:
        return await self._client.list_records(limit=limit)


class _RouterFaultSpoolClientFactory:
    def __init__(self, host: str) -> None:
        self._host = host
        self.client: _CloseCountingRouterFaultSpoolClient | None = None

    def __call__(self) -> _CloseCountingRouterFaultSpoolClient:
        client = _CloseCountingRouterFaultSpoolClient(self._host)
        self.client = client
        return client


def _create_single_attempt_channel(
    host: str,
    *,
    config: SharedConfig,
) -> grpc.aio.Channel:
    """Create the local test channel without production retry policy."""
    del config
    return grpc.aio.insecure_channel(host, options=[("grpc.enable_retries", 0)])


def _assert_missing_bearer_rejection(
    monkeypatch: MonkeyPatch,
    command: str,
) -> None:
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    monkeypatch.delenv("CU_FORGE_MCP_BEARER", raising=False)

    result = CliRunner().invoke(app, [command, "--json"])

    assert result.exit_code == 1
    assert isinstance(result.exception, ConfigurationError)
    emitted = result.stdout + str(result.exception)
    assert "requires CU_FORGE_BOOTSTRAP_BEARER" in emitted
    assert "Bearer " not in emitted
    assert "authorization" not in emitted


def _assert_sanitized_router_failure(
    monkeypatch: MonkeyPatch,
    *,
    command: str,
    operation: str,
    rpc_name: str,
) -> None:
    raw_bearer = "forge-operator-bearer-secret"
    monkeypatch.setenv("CU_FORGE_MCP_BEARER", raw_bearer)
    with _faulting_router_server() as (endpoint, servicer):
        factory = _RouterFaultSpoolClientFactory(endpoint)
        monkeypatch.setattr(
            "contextunity.forge.data.router_fault_spool_client.RouterFaultSpoolClient",
            factory,
        )
        monkeypatch.setattr(
            "contextunity.forge.data.router_fault_spool_client.create_channel",
            _create_single_attempt_channel,
        )

        servicer.operations.clear()
        result = CliRunner().invoke(app, [command, "--json"])

        assert result.exit_code == 1
        assert isinstance(result.exception, PlatformServiceError)
        assert isinstance(result.exception.__cause__, grpc.aio.AioRpcError)
        emitted = result.stdout + result.stderr + str(result.exception)
        assert f"Router {rpc_name} failed (UNAVAILABLE): upstream unavailable" in emitted
        assert raw_bearer not in emitted
        assert "Bearer" not in emitted
        assert "authorization" not in emitted
        assert "AioRpcError" not in emitted
        assert servicer.authorizations
        assert any(raw_bearer in authorization for authorization in servicer.authorizations)
        assert servicer.operations == [operation]
        assert factory.client is not None
        assert factory.client.close_calls == 1


def test_forge_fault_spool_status_is_read_only(monkeypatch: MonkeyPatch) -> None:
    client = _RecordingReadOnlyClient()
    with monkeypatch.context() as client_patch:
        _install_read_only_client(client_patch, client)

        result = CliRunner().invoke(app, ["fault-spool-status", "--json"])

        assert result.exit_code == 0, result.stdout
        assert '"pending_count": 1' in result.stdout
        assert "ReplayFaultSpool" not in result.stdout
        assert "tenant_id" not in result.stdout
        assert client.requests == ["get_status"]
        assert client.close_calls == 1
    _assert_missing_bearer_rejection(monkeypatch, "fault-spool-status")
    _assert_sanitized_router_failure(
        monkeypatch,
        command="fault-spool-status",
        operation="get_status",
        rpc_name="GetFaultSpoolStatus",
    )


def test_forge_fault_spool_records_expose_only_sanitized_projection(
    monkeypatch: MonkeyPatch,
) -> None:
    client = _RecordingReadOnlyClient()
    with monkeypatch.context() as client_patch:
        _install_read_only_client(client_patch, client)

        result = CliRunner().invoke(app, ["fault-spool-records", "--json"])

        assert result.exit_code == 0, result.stdout
        assert '"delivery_kind": "occurrence"' in result.stdout
        assert "tenant_id" not in result.stdout
        assert client.requests == ["list_records"]
        assert client.close_calls == 1
    _assert_missing_bearer_rejection(monkeypatch, "fault-spool-records")
    _assert_sanitized_router_failure(
        monkeypatch,
        command="fault-spool-records",
        operation="list_records",
        rpc_name="ListFaultSpoolRecords",
    )
    command_names = {
        name for command in app.registered_commands if (name := command.name) is not None
    }
    assert command_names == {
        "conversations",
        "debug-case",
        "debug-cases",
        "fault-spool-records",
        "fault-spool-status",
        "memory",
        "status",
        "traces",
    }
