"""In-process authorization-order regressions for ``ExecuteDispatcher``."""

from __future__ import annotations

import contextunity.router.service.mixins.execution.dispatcher as dispatcher_module
import grpc
import pytest
from contextunity.core import (
    ContextToken,
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
    router_pb2_grpc,
)
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload, is_object_dict, is_object_list
from contextunity.router.cortex.dispatcher_agent.types import (
    DispatcherState,
    make_dispatcher_state,
)
from contextunity.router.service.shield_check import ShieldCheckResult
from langchain_core.messages import AIMessage, HumanMessage

pytestmark = pytest.mark.inproc

_PROJECT_ID = "test-project"
_TENANT_ID = "test-project"
_FOREIGN_PROJECT_ID = "foreign-shared-tenant-project"


async def _execute_dispatcher(
    addr: str,
    project_id: str,
    token: ContextToken | None,
    *,
    messages: list[dict[str, str]] | None = None,
) -> contextunit_pb2.ContextUnit:
    """Invoke the generated unary RPC with an explicit requested project."""
    channel = grpc.aio.insecure_channel(addr)
    try:
        stub = router_pb2_grpc.RouterServiceStub(channel)
        request = ContextUnit(
            payload={
                "messages": (
                    messages if messages is not None else [{"role": "user", "content": "authorization ordering probe"}]
                ),
                "metadata": {"project_id": project_id},
            }
        ).to_protobuf(contextunit_pb2)
        metadata = create_grpc_metadata_with_token(token, backend=get_signing_backend()) if token is not None else None
        return await stub.ExecuteDispatcher(request, metadata=metadata)
    finally:
        await channel.close()


def _execution_token(
    token_builder: TokenBuilder,
    *,
    project_id: str = _PROJECT_ID,
    permissions: tuple[str, ...] = ("router:execute",),
    ttl_s: float = 3600.0,
) -> ContextToken:
    """Mint one request token with an exact project binding."""
    return token_builder.mint_root(
        user_ctx={},
        permissions=permissions,
        project_binding=ProjectBound(project_id),
        allowed_tenants=(_TENANT_ID,),
        user_id="inproc-dispatcher-authority",
        ttl_s=ttl_s,
    )


def _string_list(value: object) -> list[str]:
    """Narrow a dispatcher tool collection passed across the fake boundary."""
    if value is None:
        return []
    assert is_object_list(value)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("denial", "requested_project", "expected_status"),
    [
        ("missing", _PROJECT_ID, grpc.StatusCode.UNAUTHENTICATED),
        ("expired", _PROJECT_ID, grpc.StatusCode.UNAUTHENTICATED),
        ("capability", _PROJECT_ID, grpc.StatusCode.PERMISSION_DENIED),
        ("unknown", "unregistered-project", grpc.StatusCode.FAILED_PRECONDITION),
        ("foreign", _PROJECT_ID, grpc.StatusCode.UNAUTHENTICATED),
        ("shared-admin", _PROJECT_ID, grpc.StatusCode.UNAUTHENTICATED),
    ],
)
async def test_execute_dispatcher_authorizes_before_shield_or_dispatch(
    denial: str,
    requested_project: str,
    expected_status: grpc.StatusCode,
    registered_router_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Denied generated RPCs must not invoke Shield or dispatcher side effects."""
    shield_calls: list[tuple[str, str]] = []
    dispatcher_calls: list[ContextToken] = []

    async def record_shield(
        user_input: str,
        *,
        request_id: str = "",
        tenant: str = "",
    ) -> ShieldCheckResult:
        _ = request_id
        shield_calls.append((user_input, tenant))
        return ShieldCheckResult()

    async def record_dispatcher(**kwargs: object) -> DispatcherState:
        access_token = kwargs.get("access_token")
        tenant_id = kwargs.get("tenant_id")
        session_id = kwargs.get("session_id")
        platform = kwargs.get("platform")
        max_iterations = kwargs.get("max_iterations")
        allowed_tools = kwargs.get("allowed_tools")
        denied_tools = kwargs.get("denied_tools")
        assert isinstance(access_token, ContextToken)
        assert isinstance(tenant_id, str)
        assert isinstance(session_id, str)
        assert isinstance(platform, str)
        assert isinstance(max_iterations, int)
        allowed_tool_names = _string_list(allowed_tools)
        denied_tool_names = _string_list(denied_tools)
        dispatcher_calls.append(access_token)
        return make_dispatcher_state(
            messages=[],
            access_token=access_token,
            tenant_id=tenant_id,
            session_id=session_id,
            platform=platform,
            trace_id="inproc-dispatcher-authority",
            max_iterations=max_iterations,
            allowed_tools=allowed_tool_names,
            denied_tools=denied_tool_names,
        )

    monkeypatch.setattr(dispatcher_module, "check_user_input", record_shield)
    monkeypatch.setattr(dispatcher_module, "invoke_dispatcher", record_dispatcher)
    if denial == "missing":
        token = None
    elif denial == "expired":
        token = _execution_token(token_builder, ttl_s=-1.0)
    elif denial == "capability":
        token = _execution_token(token_builder, permissions=("trace:read",))
    elif denial == "unknown":
        token = _execution_token(token_builder)
    elif denial == "foreign":
        token = _execution_token(token_builder, project_id=_FOREIGN_PROJECT_ID)
    else:
        token = _execution_token(
            token_builder,
            project_id=_FOREIGN_PROJECT_ID,
            permissions=("admin:all",),
        )

    with pytest.raises(grpc.aio.AioRpcError) as exc:
        await _execute_dispatcher(registered_router_grpc_addr, requested_project, token)

    assert exc.value.code() is expected_status
    assert shield_calls == []
    assert dispatcher_calls == []


@pytest.mark.asyncio
async def test_execute_dispatcher_valid_project_runs_shield_then_dispatcher(
    registered_router_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The valid generated RPC keeps Shield, project, token, and dispatch wiring."""
    shield_calls: list[tuple[str, str]] = []
    dispatch_tokens: list[ContextToken] = []
    dispatch_projects: list[str] = []
    token = _execution_token(token_builder)

    async def allow_shield(
        user_input: str,
        *,
        request_id: str = "",
        tenant: str = "",
    ) -> ShieldCheckResult:
        _ = request_id
        shield_calls.append((user_input, tenant))
        return ShieldCheckResult()

    async def allow_dispatcher(**kwargs: object) -> DispatcherState:
        access_token = kwargs.get("access_token")
        tenant_id = kwargs.get("tenant_id")
        session_id = kwargs.get("session_id")
        platform = kwargs.get("platform")
        metadata = kwargs.get("metadata")
        max_iterations = kwargs.get("max_iterations")
        allowed_tools = kwargs.get("allowed_tools")
        denied_tools = kwargs.get("denied_tools")
        assert isinstance(access_token, ContextToken)
        assert isinstance(tenant_id, str)
        assert isinstance(session_id, str)
        assert isinstance(platform, str)
        assert is_object_dict(metadata)
        project_id = metadata.get("project_id")
        assert isinstance(project_id, str)
        assert isinstance(max_iterations, int)
        allowed_tool_names = _string_list(allowed_tools)
        denied_tool_names = _string_list(denied_tools)
        dispatch_tokens.append(access_token)
        dispatch_projects.append(project_id)
        return make_dispatcher_state(
            messages=[],
            access_token=access_token,
            tenant_id=tenant_id,
            session_id=session_id,
            platform=platform,
            trace_id="inproc-dispatcher-authority",
            max_iterations=max_iterations,
            allowed_tools=allowed_tool_names,
            denied_tools=denied_tool_names,
        )

    monkeypatch.setattr(dispatcher_module, "check_user_input", allow_shield)
    monkeypatch.setattr(dispatcher_module, "invoke_dispatcher", allow_dispatcher)

    response = await _execute_dispatcher(registered_router_grpc_addr, _PROJECT_ID, token)
    payload: ContextUnitPayload = ContextUnit.from_protobuf(response).payload

    assert payload["messages"] == []
    assert shield_calls == [("authorization ordering probe", _TENANT_ID)]
    assert dispatch_tokens == [token]
    assert dispatch_projects == [_PROJECT_ID]


@pytest.mark.asyncio
async def test_execute_dispatcher_generated_rpc_omits_prior_conversation_history(
    registered_router_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Generated ExecuteDispatcher returns only messages from this request."""
    token = _execution_token(token_builder)

    async def allow_shield(
        user_input: str,
        *,
        request_id: str = "",
        tenant: str = "",
    ) -> ShieldCheckResult:
        _ = user_input, request_id, tenant
        return ShieldCheckResult()

    async def dispatcher_with_checkpoint_history(**kwargs: object) -> DispatcherState:
        access_token = kwargs.get("access_token")
        tenant_id = kwargs.get("tenant_id")
        session_id = kwargs.get("session_id")
        platform = kwargs.get("platform")
        max_iterations = kwargs.get("max_iterations")
        allowed_tools = _string_list(kwargs.get("allowed_tools"))
        denied_tools = _string_list(kwargs.get("denied_tools"))
        assert isinstance(access_token, ContextToken)
        assert isinstance(tenant_id, str)
        assert isinstance(session_id, str)
        assert isinstance(platform, str)
        assert isinstance(max_iterations, int)
        return make_dispatcher_state(
            messages=[
                HumanMessage(content="prior checkpoint message"),
                HumanMessage(content="authorization ordering probe"),
                AIMessage(content="current request response"),
            ],
            access_token=access_token,
            tenant_id=tenant_id,
            session_id=session_id,
            platform=platform,
            trace_id="inproc-dispatcher-history",
            max_iterations=max_iterations,
            allowed_tools=allowed_tools,
            denied_tools=denied_tools,
        )

    monkeypatch.setattr(dispatcher_module, "check_user_input", allow_shield)
    monkeypatch.setattr(dispatcher_module, "invoke_dispatcher", dispatcher_with_checkpoint_history)

    response = await _execute_dispatcher(
        registered_router_grpc_addr,
        _PROJECT_ID,
        token,
        messages=[
            {"role": "user", "content": "prior checkpoint message"},
            {"role": "user", "content": "authorization ordering probe"},
        ],
    )
    payload: ContextUnitPayload = ContextUnit.from_protobuf(response).payload

    assert payload["messages"] == [{"role": "ai", "content": "current request response"}]
    assert "prior checkpoint message" not in str(payload["messages"])
    assert "authorization ordering probe" not in str(payload["messages"])


@pytest.mark.asyncio
@pytest.mark.parametrize("boundary_state", ["transformed", "absent"])
async def test_execute_dispatcher_generated_rpc_fails_closed_without_current_request_boundary(
    boundary_state: str,
    registered_router_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Generated ExecuteDispatcher never serializes unclassified result history."""
    token = _execution_token(token_builder)
    prior_content = "prior checkpoint must not leak"
    current_content = "current request must not leak"
    unclassified_content = "unclassified result must not leak"

    async def allow_shield(
        user_input: str,
        *,
        request_id: str = "",
        tenant: str = "",
    ) -> ShieldCheckResult:
        _ = user_input, request_id, tenant
        return ShieldCheckResult()

    async def dispatcher_without_current_boundary(**kwargs: object) -> DispatcherState:
        access_token = kwargs.get("access_token")
        tenant_id = kwargs.get("tenant_id")
        session_id = kwargs.get("session_id")
        platform = kwargs.get("platform")
        max_iterations = kwargs.get("max_iterations")
        allowed_tools = _string_list(kwargs.get("allowed_tools"))
        denied_tools = _string_list(kwargs.get("denied_tools"))
        assert isinstance(access_token, ContextToken)
        assert isinstance(tenant_id, str)
        assert isinstance(session_id, str)
        assert isinstance(platform, str)
        assert isinstance(max_iterations, int)
        result_messages: list[HumanMessage | AIMessage] = [HumanMessage(content=prior_content)]
        if boundary_state == "transformed":
            result_messages.append(HumanMessage(content=f"{current_content} transformed"))
        result_messages.append(AIMessage(content=unclassified_content))
        return make_dispatcher_state(
            messages=result_messages,
            access_token=access_token,
            tenant_id=tenant_id,
            session_id=session_id,
            platform=platform,
            trace_id="inproc-dispatcher-unclassified-history",
            max_iterations=max_iterations,
            allowed_tools=allowed_tools,
            denied_tools=denied_tools,
        )

    monkeypatch.setattr(dispatcher_module, "check_user_input", allow_shield)
    monkeypatch.setattr(dispatcher_module, "invoke_dispatcher", dispatcher_without_current_boundary)

    response = await _execute_dispatcher(
        registered_router_grpc_addr,
        _PROJECT_ID,
        token,
        messages=[
            {"role": "user", "content": prior_content},
            {"role": "user", "content": current_content},
        ],
    )
    payload: ContextUnitPayload = ContextUnit.from_protobuf(response).payload

    assert payload["messages"] == []
    serialized_messages = str(payload["messages"])
    assert prior_content not in serialized_messages
    assert current_content not in serialized_messages
    assert unclassified_content not in serialized_messages


@pytest.mark.asyncio
async def test_execute_dispatcher_generated_rpc_fails_closed_with_empty_request_messages(
    registered_router_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty request has no response-history boundary to authorize output."""
    token = _execution_token(token_builder)
    prior_content = "prior history must not leak to empty request"
    unclassified_content = "unclassified result must not leak to empty request"

    async def dispatcher_with_history_without_request(**kwargs: object) -> DispatcherState:
        access_token = kwargs.get("access_token")
        tenant_id = kwargs.get("tenant_id")
        session_id = kwargs.get("session_id")
        platform = kwargs.get("platform")
        max_iterations = kwargs.get("max_iterations")
        allowed_tools = _string_list(kwargs.get("allowed_tools"))
        denied_tools = _string_list(kwargs.get("denied_tools"))
        assert isinstance(access_token, ContextToken)
        assert isinstance(tenant_id, str)
        assert isinstance(session_id, str)
        assert isinstance(platform, str)
        assert isinstance(max_iterations, int)
        return make_dispatcher_state(
            messages=[
                HumanMessage(content=prior_content),
                AIMessage(content=unclassified_content),
            ],
            access_token=access_token,
            tenant_id=tenant_id,
            session_id=session_id,
            platform=platform,
            trace_id="inproc-dispatcher-empty-request-history",
            max_iterations=max_iterations,
            allowed_tools=allowed_tools,
            denied_tools=denied_tools,
        )

    monkeypatch.setattr(dispatcher_module, "invoke_dispatcher", dispatcher_with_history_without_request)

    response = await _execute_dispatcher(
        registered_router_grpc_addr,
        _PROJECT_ID,
        token,
        messages=[],
    )
    payload: ContextUnitPayload = ContextUnit.from_protobuf(response).payload

    assert payload["messages"] == []
    serialized_messages = str(payload["messages"])
    assert prior_content not in serialized_messages
    assert unclassified_content not in serialized_messages
