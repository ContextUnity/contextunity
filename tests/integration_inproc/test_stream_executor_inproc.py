"""Authenticated executor-stream registration through the generated Router service."""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core import (
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
    router_pb2_grpc,
)
from contextunity.core.sdk.payload import get_str
from contextunity.core.sdk.streaming.delivery import ExecutorReady, ExecutorRegistered, parse_delivery_message
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload

pytestmark = pytest.mark.inproc

_PROJECT_ID = "test-project"
_TENANT_ID = "stream-fixture-tenant"
_GRAPH_KEY = "stream-fixture-graph"
_REGISTERED_TOOLS = ("stream-read", "stream-write")


@dataclass(frozen=True)
class AuthenticatedExecutorReadyStream:
    """Generated ready request and canonical metadata for one registered executor."""

    executor_instance_id: UUID
    metadata: GrpcMetadata
    requests: tuple[contextunit_pb2.ContextUnit, ...]


async def _requests(
    messages: tuple[contextunit_pb2.ContextUnit, ...],
) -> AsyncIterator[contextunit_pb2.ContextUnit]:
    for message in messages:
        yield message


@pytest.fixture
async def authenticated_registered_executor_ready(
    router_grpc_addr: str,
    token_builder: TokenBuilder,
) -> AsyncGenerator[AuthenticatedExecutorReadyStream]:
    """Register graph-scoped tools, then yield a project-bound ready subset stream."""
    registration = token_builder.mint_root(
        user_ctx={},
        permissions=(f"tools:register:{_PROJECT_ID}",),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=(_TENANT_ID,),
        user_id="stream-fixture-user",
        ttl_s=3600.0,
    )
    executor = token_builder.mint_root(
        user_ctx={},
        permissions=("stream:executor",),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=(_TENANT_ID,),
        user_id="stream-fixture-user",
        ttl_s=3600.0,
    )
    bundle: ContextUnitPayload = {
        "project_id": _PROJECT_ID,
        "allowed_tenants": [_TENANT_ID],
        "default_graph": _GRAPH_KEY,
        "graph": {
            _GRAPH_KEY: {
                "builtin": "dispatcher",
                "config": {
                    "federated_tools": [
                        {
                            "name": tool_name,
                            "type": "bidi",
                            "description": "Test executor tool",
                            "config": {"project_id": _PROJECT_ID},
                        }
                        for tool_name in _REGISTERED_TOOLS
                    ]
                },
            }
        },
        "policy": {},
    }
    channel = grpc.aio.insecure_channel(router_grpc_addr)
    try:
        stub = router_pb2_grpc.RouterServiceStub(channel)
        registered_pb = await stub.RegisterManifest(
            ContextUnit(payload={"bundle": bundle}).to_protobuf(contextunit_pb2),
            metadata=create_grpc_metadata_with_token(registration, backend=get_signing_backend()),
        )
        registered = ContextUnit.from_protobuf(registered_pb).payload
        assert get_str(registered, "status") == "ok"

        executor_instance_id = uuid4()
        ready = ExecutorReady(
            project_id=_PROJECT_ID,
            executor_instance_id=executor_instance_id,
            tools=(_REGISTERED_TOOLS[0],),
            resume_window_seconds=300,
        )
        yield AuthenticatedExecutorReadyStream(
            executor_instance_id=executor_instance_id,
            metadata=create_grpc_metadata_with_token(executor, backend=get_signing_backend()),
            requests=(ContextUnit(payload=ready.to_payload()).to_protobuf(contextunit_pb2),),
        )
    finally:
        await channel.close()


@pytest.mark.asyncio
async def test_authenticated_registered_executor_ready_accepts_registered_tool_subset(
    router_grpc_addr: str,
    authenticated_registered_executor_ready: AuthenticatedExecutorReadyStream,
) -> None:
    """Generated gRPC accepts an authenticated executor's registered tool subset."""
    channel = grpc.aio.insecure_channel(router_grpc_addr)
    try:
        stream = router_pb2_grpc.RouterServiceStub(channel).ToolExecutorStream(
            _requests(authenticated_registered_executor_ready.requests),
            metadata=authenticated_registered_executor_ready.metadata,
        )
        responses = [ContextUnit.from_protobuf(response).payload async for response in stream]
    finally:
        await channel.close()

    assert len(responses) == 1
    registered = parse_delivery_message(responses[0])
    assert isinstance(registered, ExecutorRegistered)
    assert registered.project_id == _PROJECT_ID
    assert registered.executor_instance_id == authenticated_registered_executor_ready.executor_instance_id
