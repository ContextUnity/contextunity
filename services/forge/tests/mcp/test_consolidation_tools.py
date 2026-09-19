"""Forge consolidation caller, authorization, redaction, and lifecycle proof."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Literal, NoReturn
from uuid import UUID

import grpc
import httpx
import pytest
from contextunity.brain.consolidation import ConsolidationCoordinator
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.service.handlers.consolidation import ConsolidationHandlersMixin
from contextunity.core import contextunit_pb2
from contextunity.core.authz import (
    VerifiedAuthContext,
    get_auth_context,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.consolidation import (
    ConsolidationEvidenceWindow,
    ConsolidationRequest,
    ConsolidationRun,
    ConsolidationRunExplanation,
)
from contextunity.core.engrams import EngramEvidenceUuidRef, EngramKind
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.types import ContextUnitPayload, GrpcMetadata
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import JsonDict
from fastmcp import FastMCP
from fastmcp.client import Client
from fastmcp.exceptions import ToolError

from contextunity.forge.auth import mcp as mcp_auth
from contextunity.forge.auth.operator_bearer import resolve_operator_bearer_string
from contextunity.forge.lab import brain_client
from contextunity.forge.lab.brain_client import OperatorBrainClient
from contextunity.forge.lab.core.exceptions import ForgeBrainDependencyTimeoutError
from contextunity.forge.lab.mcp.tools import consolidation
from contextunity.forge.mcp.errors import ContextUnityMcpErrorMiddleware

_OPERATION_ID = UUID("11111111-1111-1111-1111-111111111111")
_RUN_ID = UUID("22222222-2222-2222-2222-222222222222")
_EVIDENCE_ID = UUID("33333333-3333-3333-3333-333333333333")
_REQUEST = ConsolidationRequest(
    operation_id=_OPERATION_ID,
    scope=SearchScope(mode="descendants", path="project.notes", max_depth=2),
    evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=_EVIDENCE_ID),),
    evidence_window=ConsolidationEvidenceWindow(max_candidates=7),
    kind=EngramKind.RUNBOOK,
    submitted_confidence=0.75,
)
_READ_TOOLS = ("get_consolidation_run", "explain_consolidation_run")
_ALL_TOOLS = ("start_consolidation", *_READ_TOOLS)


def _run(
    status: Literal["planned", "gate_off", "dispatch_pending"] = "planned",
) -> ConsolidationRun:
    return ConsolidationRun(
        run_id=_RUN_ID,
        operation_id=_OPERATION_ID,
        request_digest=_REQUEST.canonical_digest(),
        status=status,
        scope=_REQUEST.scope,
        awaiting_resume=status == "dispatch_pending",
        reason="worker_dispatch_unconfirmed" if status == "dispatch_pending" else None,
    )


class _Brain:
    def __init__(self) -> None:
        self.run = _run()
        self.explanation: ConsolidationRunExplanation | None = ConsolidationRunExplanation(
            run=_run("dispatch_pending"),
            next_action="resume_start",
        )
        self.requests: list[ConsolidationRequest] = []
        self.reads: list[UUID] = []
        self.events: list[str] = []
        self.failure: BaseException | None = None
        self.hold = False
        self.started = asyncio.Event()

    async def _invoke(self, operation: str) -> None:
        self.events.append(operation)
        self.started.set()
        if self.failure is not None:
            raise self.failure
        if self.hold:
            await asyncio.Event().wait()

    async def start_consolidation(self, request: ConsolidationRequest) -> ConsolidationRun:
        self.requests.append(request)
        await self._invoke("start")
        return self.run

    async def get_consolidation_run(self, run_id: UUID) -> ConsolidationRunExplanation | None:
        self.reads.append(run_id)
        await self._invoke("get")
        return self.explanation

    async def close(self) -> None:
        self.events.append("close")


@pytest.fixture
def brain(monkeypatch: pytest.MonkeyPatch) -> _Brain:
    client = _Brain()

    def factory(*, label: str) -> _Brain:
        assert label == "consolidation"
        client.events.append("open")
        return client

    monkeypatch.setattr(consolidation, "brain_client_from_operator_bearer", factory)
    return client


def _server() -> FastMCP:
    server = FastMCP("consolidation-test")
    server.add_middleware(ContextUnityMcpErrorMiddleware())
    consolidation.register(server)
    return server


def _arguments(tool_name: str) -> JsonDict:
    if tool_name == "start_consolidation":
        return {"request": _REQUEST.model_dump(mode="json")}
    return {"run_id": str(_RUN_ID)}


async def _call_direct(tool_name: str) -> ConsolidationRun | ConsolidationRunExplanation:
    if tool_name == "start_consolidation":
        return await consolidation.start_consolidation(_REQUEST)
    if tool_name == "get_consolidation_run":
        return await consolidation.get_consolidation_run(_RUN_ID)
    return await consolidation.explain_consolidation_run(_RUN_ID)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["planned", "gate_off"])
async def test_trigger_forwards_exact_canonical_intent_and_returns_brain_decision(
    brain: _Brain,
    status: Literal["planned", "gate_off"],
) -> None:
    brain.run = _run(status)
    async with Client(_server()) as client:
        result = await client.call_tool("start_consolidation", _arguments("start_consolidation"))
    assert result.structured_content == brain.run.model_dump(mode="json")
    assert brain.requests == [_REQUEST]
    assert brain.events == ["open", "start", "close"]
    assert brain.reads == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {"operation_id": None},
        {"operation_id": "invalid"},
        {"mode": "automatic"},
        {"tenant_id": "foreign"},
        {"project_id": "foreign"},
        {"scope": {"mode": "exact"}},
        {"scope": {"mode": "tenant", "path": "project"}},
        {"evidence_refs": [{"kind": "raw", "text": "private-evidence"}]},
        {"evidence_refs": [{"kind": "brain_cell", "id": str(_EVIDENCE_ID)}] * 2},
        {"evidence_refs": [{"kind": "brain_cell", "id": str(_EVIDENCE_ID)}] * 65},
        {"evidence_window": {"max_candidates": 65}},
        {"submitted_confidence": True},
        {"submitted_confidence": "0.5"},
        {"submitted_confidence": 1.1},
    ],
)
async def test_invalid_trigger_is_rejected_before_brain_opens(
    brain: _Brain, change: JsonDict
) -> None:
    request = _REQUEST.model_dump(mode="json") | change
    async with Client(_server()) as client:
        with pytest.raises(ToolError):
            await client.call_tool("start_consolidation", {"request": request})
    assert brain.events == []
    assert brain.requests == []


@pytest.mark.asyncio
async def test_missing_operation_identity_is_not_inferred(brain: _Brain) -> None:
    request = _REQUEST.model_dump(mode="json", exclude={"operation_id"})
    async with Client(_server()) as client:
        with pytest.raises(ToolError):
            await client.call_tool("start_consolidation", {"request": request})
    assert brain.events == []


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", _READ_TOOLS)
async def test_status_and_explain_preserve_canonical_resume_hint_without_triggering(
    brain: _Brain,
    tool_name: str,
) -> None:
    async with Client(_server()) as client:
        result = await client.call_tool(tool_name, _arguments(tool_name))
    assert brain.explanation is not None
    assert result.structured_content == brain.explanation.model_dump(mode="json")
    assert brain.reads == [_RUN_ID]
    assert brain.requests == []
    assert brain.events == ["open", "get", "close"]


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", _READ_TOOLS)
@pytest.mark.parametrize(
    "arguments",
    [
        {"run_id": "invalid"},
        {"run_id": str(_RUN_ID), "tenant_id": "foreign"},
        {},
    ],
)
async def test_invalid_read_identity_never_opens_brain(
    brain: _Brain,
    tool_name: str,
    arguments: JsonDict,
) -> None:
    async with Client(_server()) as client:
        with pytest.raises(ToolError):
            await client.call_tool(tool_name, arguments)
    assert brain.events == []


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", _READ_TOOLS)
async def test_missing_run_fails_closed_without_resume(brain: _Brain, tool_name: str) -> None:
    brain.explanation = None
    async with Client(_server()) as client:
        with pytest.raises(ToolError, match="FORGE_CONSOLIDATION_UNAVAILABLE"):
            await client.call_tool(tool_name, _arguments(tool_name))
    assert brain.events == ["open", "get", "close"]
    assert brain.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", _ALL_TOOLS)
async def test_rpc_failure_closes_then_propagates_without_retry(
    brain: _Brain, tool_name: str
) -> None:
    failure = PlatformServiceError("Brain unavailable")
    brain.failure = failure
    with pytest.raises(PlatformServiceError) as raised:
        await _call_direct(tool_name)
    assert raised.value is failure
    operation = "start" if tool_name == "start_consolidation" else "get"
    assert brain.events == ["open", operation, "close"]


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", _ALL_TOOLS)
async def test_timeout_preserves_typed_error_and_closes(
    brain: _Brain,
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
) -> None:
    monkeypatch.setattr(brain_client, "_MCP_BRAIN_INTERACTION_TIMEOUT_SECONDS", 0.01)
    brain.hold = True
    with pytest.raises(ForgeBrainDependencyTimeoutError):
        await _call_direct(tool_name)
    operation = "start" if tool_name == "start_consolidation" else "get"
    assert brain.events[:2] == ["open", operation]
    assert brain.events[2:] and set(brain.events[2:]) == {"close"}


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", _ALL_TOOLS)
async def test_cancellation_closes_then_reraises_cancelled_error(
    brain: _Brain, tool_name: str
) -> None:
    brain.hold = True
    task = asyncio.create_task(_call_direct(tool_name))
    await brain.started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    operation = "start" if tool_name == "start_consolidation" else "get"
    assert brain.events[:2] == ["open", operation]
    assert brain.events[2:] and set(brain.events[2:]) == {"close"}


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", _ALL_TOOLS)
async def test_public_response_budget_rejects_before_exposure_after_close(
    brain: _Brain,
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
) -> None:
    response = brain.run if tool_name == "start_consolidation" else brain.explanation
    assert response is not None
    monkeypatch.setattr(
        consolidation, "_MAX_RESPONSE_BYTES", len(response.model_dump_json().encode()) - 1
    )
    async with _http_client(monkeypatch) as client:
        rejected = await _post_tool(client, tool_name, "dual-writer")
    _assert_error_only_response(rejected, "FORGE_CONSOLIDATION_RESPONSE_TOO_LARGE")
    operation = "start" if tool_name == "start_consolidation" else "get"
    assert brain.events == ["open", operation, "close"]


@pytest.mark.asyncio
async def test_shared_catalog_declares_one_trigger_and_two_read_only_tools() -> None:
    from contextunity.forge.mcp.server import local_mcp, mcp

    expected = {
        "start_consolidation": (
            "Create or resume one canonical run; Brain requires brain:write and admin:write."
        ),
        "get_consolidation_run": (
            "Read one canonical redacted run status without dispatching or resuming work."
        ),
        "explain_consolidation_run": (
            "Read one canonical redacted run explanation without dispatching or resuming work."
        ),
    }
    isolated = {tool.name for tool in await _server().list_tools()}
    assert isolated == set(_ALL_TOOLS)
    for server in (mcp, local_mcp):
        catalog = {tool.name: tool for tool in await server.list_tools()}
        for name, description in expected.items():
            tool = catalog[name]
            assert tool.description == description
            assert tool.annotations is not None
            assert tool.annotations.read_only_hint is (name in _READ_TOOLS)
            assert tool.annotations.destructive_hint is (name == "start_consolidation")
            assert tool.annotations.idempotent_hint is True
            assert tool.annotations.open_world_hint is False


def _verify_bearer(bearer: str | None) -> ContextToken | None:
    permissions = {
        "brain-reader": (Permissions.BRAIN_READ,),
        "brain-writer": (Permissions.BRAIN_WRITE,),
        "dual-writer": (Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE),
        "admin-writer": (Permissions.ADMIN_WRITE,),
        "admin-reader": (Permissions.ADMIN_READ,),
    }.get(bearer or "")
    if permissions is None:
        return None
    return ContextToken(
        token_id="operator",
        user_id="operator-user",
        permissions=permissions,
        allowed_tenants=("tenant-a",),
        project_binding=ProjectBound(project_id="project-a"),
    )


@asynccontextmanager
async def _http_client(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[httpx.AsyncClient]:
    from contextunity.forge.mcp import server as server_module

    @asynccontextmanager
    async def lifespan(_server: FastMCP) -> AsyncGenerator[None]:
        yield

    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", _verify_bearer)
    monkeypatch.setattr(server_module.mcp, "_lifespan", lifespan)
    app = server_module.mcp.http_app(stateless_http=True, json_response=True)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"accept": "application/json, text/event-stream"},
        ) as client,
    ):
        yield client


async def _post_tool(client: httpx.AsyncClient, name: str, bearer: str | None) -> httpx.Response:
    return await client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": _arguments(name)},
        },
        headers={"authorization": f"Bearer {bearer}"} if bearer else {},
    )


def _assert_error_only_response(response: httpx.Response, error_code: str) -> None:
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["isError"] is True
    assert "structuredContent" not in result
    assert "data" not in result
    assert error_code in response.text
    for value in (str(_RUN_ID), str(_OPERATION_ID), _REQUEST.canonical_digest()):
        assert value not in response.text


class _ReadStub:
    def __init__(self, payload: ContextUnitPayload, events: list[str]) -> None:
        self.payload = payload
        self.events = events

    async def GetConsolidationRun(
        self,
        request: contextunit_pb2.ContextUnit,
        *,
        metadata: GrpcMetadata,
    ) -> contextunit_pb2.ContextUnit:
        assert ContextUnit.from_protobuf(request).payload == {"run_id": str(_RUN_ID)}
        assert metadata == (("authorization", "Bearer brain-reader"),)
        self.events.append("get")
        return ContextUnit(payload=self.payload).to_protobuf(contextunit_pb2)


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", _READ_TOOLS)
@pytest.mark.parametrize("boundary", ["explanation", "run"])
async def test_http_reads_reject_nonempty_raw_content_at_sdk_response_boundary(
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
    boundary: str,
) -> None:
    explanation = ConsolidationRunExplanation(
        run=_run("dispatch_pending"), next_action="resume_start"
    )
    expected = explanation.model_dump(mode="json")
    events: list[str] = []
    stub = _ReadStub(explanation.model_dump(mode="json"), events)
    sentinel = "PRIVATE-CONSOLIDATION-EVIDENCE-DO-NOT-EXPOSE"

    def factory(*, label: str) -> OperatorBrainClient:
        assert label == "consolidation"
        bearer = resolve_operator_bearer_string()
        assert bearer == "brain-reader"
        token = _verify_bearer(bearer)
        assert token is not None
        client = OperatorBrainClient(host="127.0.0.1:1", token=token, bearer=bearer)
        monkeypatch.setattr(client, "_stub", stub)
        original_close = client.close

        async def close() -> None:
            events.append("close")
            await original_close()

        monkeypatch.setattr(client, "close", close)
        events.append("open")
        return client

    monkeypatch.setattr(consolidation, "brain_client_from_operator_bearer", factory)
    async with _http_client(monkeypatch) as client:
        accepted = await _post_tool(client, tool_name, "brain-reader")
        assert accepted.status_code == 200, accepted.text
        result = accepted.json()["result"]
        assert result["isError"] is False
        assert result["structuredContent"] == expected
        assert json.loads(result["content"][0]["text"]) == expected
        assert events == ["open", "get", "close"]
        if boundary == "explanation":
            stub.payload["redacted_analysis"] = sentinel
        else:
            stub.payload["run"] = {**explanation.run.model_dump(mode="json"), "markdown": sentinel}
        rejected = await _post_tool(client, tool_name, "brain-reader")
    _assert_error_only_response(rejected, "LOCAL_EVIDENCE_INVALID_ARGUMENT")
    assert sentinel not in rejected.text
    assert events == ["open", "get", "close", "open", "get", "close"]


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", _ALL_TOOLS)
async def test_http_permission_denial_precedes_brain_then_admits_its_declared_scope(
    brain: _Brain,
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
) -> None:
    allowed = "brain-writer" if tool_name == "start_consolidation" else "brain-reader"
    denied = "brain-reader" if tool_name == "start_consolidation" else "admin-reader"
    async with _http_client(monkeypatch) as client:
        for bearer in (None, "invalid", "admin-writer", denied):
            response = await _post_tool(client, tool_name, bearer)
            assert response.status_code == 200, response.text
            assert response.json()["result"]["isError"] is True
            assert brain.events == []
        accepted = await _post_tool(client, tool_name, allowed)
    assert accepted.status_code == 200, accepted.text
    expected = brain.run if tool_name == "start_consolidation" else brain.explanation
    assert expected is not None
    assert accepted.json()["result"]["structuredContent"] == expected.model_dump(mode="json")
    operation = "start" if tool_name == "start_consolidation" else "get"
    assert brain.events == ["open", operation, "close"]


class _HandlerContext(grpc.ServicerContext):
    def is_active(self) -> bool:
        return True

    def time_remaining(self) -> float:
        return 25.0

    def cancel(self) -> bool:
        return False

    def add_callback(self, callback: Callable[[], None]) -> bool:
        return False

    def peer(self) -> str:
        return "test-component"

    def peer_identities(self) -> Sequence[bytes] | None:
        return None

    def peer_identity_key(self) -> str | None:
        return None

    def auth_context(self) -> Mapping[str, bytes]:
        return {}

    def send_initial_metadata(self, initial_metadata: Sequence[tuple[str, str | bytes]]) -> None:
        pass

    def set_trailing_metadata(self, trailing_metadata: Sequence[tuple[str, str | bytes]]) -> None:
        pass

    def abort(self, code: grpc.StatusCode, details: str) -> NoReturn:
        raise grpc.aio.AioRpcError(code, grpc.aio.Metadata(), grpc.aio.Metadata(), details)

    def abort_with_status(self, status: grpc.Status) -> NoReturn:
        raise grpc.RpcError(str(status))

    def set_code(self, code: grpc.StatusCode) -> None:
        pass

    def set_details(self, details: str) -> None:
        pass

    def invocation_metadata(self) -> tuple[tuple[str, str | bytes], ...]:
        return ()


class _Coordinator(ConsolidationCoordinator):
    def __init__(self) -> None:
        self.calls: list[ConsolidationRequest] = []

    async def start(
        self,
        *,
        subject: EngramVerifiedSubject,
        request: ConsolidationRequest,
    ) -> ConsolidationRun:
        assert subject.row_keys() == ("tenant-a", "operator-user", "project-a")
        self.calls.append(request)
        return _run()


class _HandlerStub:
    def __init__(self, coordinator: _Coordinator) -> None:
        self.handler = object.__new__(ConsolidationHandlersMixin)
        self.handler.consolidation_coordinator = coordinator
        self.bearers: list[str] = []

    async def StartConsolidation(
        self,
        request: contextunit_pb2.ContextUnit,
        *,
        metadata: GrpcMetadata,
    ) -> contextunit_pb2.ContextUnit:
        assert len(metadata) == 1 and metadata[0][0] == "authorization"
        authorization = metadata[0][1]
        assert isinstance(authorization, str)
        bearer = authorization.removeprefix("Bearer ")
        self.bearers.append(bearer)
        token = _verify_bearer(bearer)
        assert token is not None
        prior = get_auth_context()
        set_auth_context(VerifiedAuthContext.from_token(token, bearer))
        try:
            return await self.handler.StartConsolidation(request, _HandlerContext())
        finally:
            if prior is None:
                reset_auth_context()
            else:
                set_auth_context(prior)


@pytest.mark.asyncio
async def test_http_brain_write_admission_preserves_sdk_and_brain_dual_authorization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coordinator = _Coordinator()
    stub = _HandlerStub(coordinator)
    events: list[str] = []

    def factory(*, label: str) -> OperatorBrainClient:
        assert label == "consolidation"
        bearer = resolve_operator_bearer_string()
        assert bearer is not None
        token = _verify_bearer(bearer)
        assert token is not None
        client = OperatorBrainClient(host="127.0.0.1:1", token=token, bearer=bearer)
        monkeypatch.setattr(client, "_stub", stub)
        original_close = client.close

        async def close() -> None:
            events.append("close")
            await original_close()

        monkeypatch.setattr(client, "close", close)
        events.append("open")
        return client

    monkeypatch.setattr(consolidation, "brain_client_from_operator_bearer", factory)
    async with _http_client(monkeypatch) as client:
        denied = await _post_tool(client, "start_consolidation", "brain-writer")
        _assert_error_only_response(denied, "PLATFORM_SERVICE_ERROR")
        assert "PERMISSION_DENIED" in denied.text
        assert stub.bearers == ["brain-writer"]
        assert coordinator.calls == []
        assert events == ["open", "close"]
        accepted = await _post_tool(client, "start_consolidation", "dual-writer")
        assert accepted.json()["result"]["structuredContent"] == _run().model_dump(mode="json")
        assert coordinator.calls == [_REQUEST]
        assert stub.bearers == ["brain-writer", "dual-writer"]
        assert events == ["open", "close", "open", "close"]
        unknown = await _post_tool(client, "consolidation_write", "dual-writer")
        assert unknown.json()["result"]["isError"] is True
        assert "not authorized for HTTP transport" in unknown.text
        assert coordinator.calls == [_REQUEST]
