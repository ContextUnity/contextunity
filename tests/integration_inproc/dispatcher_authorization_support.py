"""Shared RouterHarness setup and fake dispatcher seams for ``ExecuteDispatcher`` tests."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager

import pytest
from contextunity.core import (
    ContextToken,
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
)
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import is_object_list
from contextunity.router.cortex.dispatcher_agent.types import DispatcherState, make_dispatcher_state
from contextunity.router.service.shield_check import ShieldCheckResult
from langchain_core.messages import AIMessage, HumanMessage

from tests.integration_inproc.conftest import register_inproc_router_manifest, skip_inproc_graph_compile
from tests.integration_inproc.router.harness import RouterHarness

PROJECT_ID = "test-project"
TENANT_ID = "test-project"


@asynccontextmanager
async def registered_router(
    token_builder: TokenBuilder, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[RouterHarness]:
    """Router with graphs seeded through RegisterManifest, without compiling them."""
    async with RouterHarness(tenants=(TENANT_ID,), redis_mode="disabled") as router:
        skip_inproc_graph_compile(monkeypatch)
        await register_inproc_router_manifest(router.address, token_builder)
        yield router


async def execute_dispatcher(
    router: RouterHarness,
    project_id: str,
    token: ContextToken | None,
    *,
    messages: list[dict[str, str]] | None = None,
) -> contextunit_pb2.ContextUnit:
    """Invoke the generated unary RPC with an explicit requested project."""
    request = ContextUnit(
        payload={
            "messages": (
                messages if messages is not None else [{"role": "user", "content": "authorization ordering probe"}]
            ),
            "metadata": {"project_id": project_id},
        }
    ).to_protobuf(contextunit_pb2)
    metadata = create_grpc_metadata_with_token(token, backend=get_signing_backend()) if token is not None else None
    async with router.stub() as stub:
        return await stub.ExecuteDispatcher(request, metadata=metadata)


def execution_token(
    token_builder: TokenBuilder,
    *,
    project_id: str = PROJECT_ID,
    permissions: tuple[str, ...] = ("router:execute",),
    ttl_s: float = 3600.0,
) -> ContextToken:
    """Mint one request token with an exact project binding."""
    return token_builder.mint_root(
        user_ctx={},
        permissions=permissions,
        project_binding=ProjectBound(project_id),
        allowed_tenants=(TENANT_ID,),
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


def dispatcher_state(
    kwargs: dict[str, object],
    *,
    trace_id: str,
    messages: Sequence[HumanMessage | AIMessage] = (),
) -> DispatcherState:
    """Check the types the servicer passes to ``invoke_dispatcher`` and answer with ``messages``."""
    access_token = kwargs.get("access_token")
    tenant_id = kwargs.get("tenant_id")
    session_id = kwargs.get("session_id")
    platform = kwargs.get("platform")
    max_iterations = kwargs.get("max_iterations")
    assert isinstance(access_token, ContextToken)
    assert isinstance(tenant_id, str)
    assert isinstance(session_id, str)
    assert isinstance(platform, str)
    assert isinstance(max_iterations, int)
    return make_dispatcher_state(
        messages=list(messages),
        access_token=access_token,
        tenant_id=tenant_id,
        session_id=session_id,
        platform=platform,
        trace_id=trace_id,
        max_iterations=max_iterations,
        allowed_tools=_string_list(kwargs.get("allowed_tools")),
        denied_tools=_string_list(kwargs.get("denied_tools")),
    )


async def allow_shield(user_input: str, *, request_id: str = "", tenant: str = "") -> ShieldCheckResult:
    _ = user_input, request_id, tenant
    return ShieldCheckResult()
