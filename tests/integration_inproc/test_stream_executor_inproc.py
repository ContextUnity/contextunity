"""Authenticated executor-stream registration through the generated Router service."""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
from contextunity.core import (
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
)
from contextunity.core.sdk.payload import get_str
from contextunity.core.sdk.streaming.delivery import ExecutorReady, ExecutorRegistered, parse_delivery_message
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import JsonDict

from tests.integration_inproc.router.harness import RouterHarness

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
async def stream_router() -> AsyncGenerator[RouterHarness]:
    async with RouterHarness(tenants=(_TENANT_ID,), redis_mode="disabled") as harness:
        yield harness


def _bundle() -> JsonDict:
    """A dispatcher graph exposing two federated executor tools."""
    return {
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


@pytest.fixture
async def authenticated_registered_executor_ready(
    stream_router: RouterHarness,
    token_builder: TokenBuilder,
) -> AuthenticatedExecutorReadyStream:
    """Register graph-scoped tools, then return a project-bound ready subset stream."""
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
    registered = await stream_router.register_manifest(_bundle(), token=registration)
    assert get_str(registered, "status") == "ok"

    executor_instance_id = uuid4()
    ready = ExecutorReady(
        project_id=_PROJECT_ID,
        executor_instance_id=executor_instance_id,
        tools=(_REGISTERED_TOOLS[0],),
        resume_window_seconds=300,
    )
    return AuthenticatedExecutorReadyStream(
        executor_instance_id=executor_instance_id,
        metadata=create_grpc_metadata_with_token(executor, backend=get_signing_backend()),
        requests=(ContextUnit(payload=ready.to_payload()).to_protobuf(contextunit_pb2),),
    )


@pytest.mark.asyncio
async def test_authenticated_registered_executor_ready_accepts_registered_tool_subset(
    stream_router: RouterHarness,
    authenticated_registered_executor_ready: AuthenticatedExecutorReadyStream,
) -> None:
    """Generated gRPC accepts an authenticated executor's registered tool subset."""
    async with stream_router.stub() as stub:
        stream = stub.ToolExecutorStream(
            _requests(authenticated_registered_executor_ready.requests),
            metadata=authenticated_registered_executor_ready.metadata,
        )
        responses = [ContextUnit.from_protobuf(response).payload async for response in stream]

    assert len(responses) == 1
    registered = parse_delivery_message(responses[0])
    assert isinstance(registered, ExecutorRegistered)
    assert registered.project_id == _PROJECT_ID
    assert registered.executor_instance_id == authenticated_registered_executor_ready.executor_instance_id
