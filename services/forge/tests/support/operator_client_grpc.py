"""Typed gRPC boundary harnesses for Forge operator-client contracts."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.narrowing import as_str
from contextunity.core.permissions import Permissions, has_introspection_access
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import verify_token_string
from contextunity.core.tokens import ContextToken
from contextunity.core.types import ContextUnitPayload


@dataclass(frozen=True)
class OperatorClientRequest:
    """One authenticated request received through a generated gRPC service."""

    payload: ContextUnitPayload
    provenance: list[str]
    bearer: str
    token: ContextToken


class OperatorClientGrpcServer:
    """Record typed Router and Brain calls with one signed-bearer verifier."""

    def __init__(self, *, platform_secret: str, prompt_lookup: ContextUnitPayload) -> None:
        self._verifier = HmacBackend("platform", platform_secret)
        self._prompt_lookup = prompt_lookup
        self.router_requests: list[OperatorClientRequest] = []
        self.brain_requests: list[OperatorClientRequest] = []

    def _request(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> OperatorClientRequest:
        bearer = ""
        for key, value in context.invocation_metadata() or ():
            if key == "authorization" and value.startswith("Bearer "):
                bearer = value[7:]
                break
        if not bearer:
            raise AssertionError("expected a Bearer authorization header")
        token = verify_token_string(bearer, self._verifier)
        if token is None:
            raise AssertionError("expected a signature-valid operator bearer")
        unit = ContextUnit.from_protobuf(request)
        return OperatorClientRequest(
            payload=unit.payload,
            provenance=unit.provenance,
            bearer=bearer,
            token=token,
        )

    async def IntrospectRegistrations(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        operator_request = self._request(request, context)
        self.router_requests.append(operator_request)
        project_id = as_str(operator_request.payload.get("project_id"))
        tenant_id = as_str(operator_request.payload.get("tenant_id"))
        if not project_id or not tenant_id:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT, "prompt lookup requires project and tenant"
            )
        if not operator_request.token.has_permission(Permissions.ROUTER_INTROSPECT):
            await context.abort(
                grpc.StatusCode.PERMISSION_DENIED, "prompt lookup requires introspection"
            )
        if not has_introspection_access(operator_request.token.permissions, project_id):
            await context.abort(
                grpc.StatusCode.PERMISSION_DENIED, "prompt lookup requires project introspection"
            )
        if not operator_request.token.can_access_tenant(tenant_id):
            await context.abort(
                grpc.StatusCode.PERMISSION_DENIED, "prompt lookup tenant is outside scope"
            )
        response: contextunit_pb2.ContextUnit = ContextUnit(
            payload={"prompt_lookup": self._prompt_lookup}
        ).to_protobuf(contextunit_pb2)
        return response

    async def QueryCells(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> AsyncGenerator[contextunit_pb2.ContextUnit]:
        self.brain_requests.append(self._request(request, context))
        response: contextunit_pb2.ContextUnit = ContextUnit(payload={}).to_protobuf(contextunit_pb2)
        yield response


@asynccontextmanager
async def operator_client_grpc_server(
    *,
    platform_secret: str,
    prompt_lookup: ContextUnitPayload,
) -> AsyncGenerator[tuple[str, OperatorClientGrpcServer]]:
    """Serve generated Router and Brain APIs over actual grpc.aio transports."""
    servicer = OperatorClientGrpcServer(
        platform_secret=platform_secret,
        prompt_lookup=prompt_lookup,
    )
    server = grpc.aio.server()
    router_handler = grpc.method_handlers_generic_handler(
        "contextunity.router.RouterService",
        {
            "IntrospectRegistrations": grpc.unary_unary_rpc_method_handler(
                servicer.IntrospectRegistrations,
                request_deserializer=contextunit_pb2.ContextUnit.FromString,
                response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
            )
        },
    )
    brain_handler = grpc.method_handlers_generic_handler(
        "contextunity.brain.BrainService",
        {
            "QueryCells": grpc.unary_stream_rpc_method_handler(
                servicer.QueryCells,
                request_deserializer=contextunit_pb2.ContextUnit.FromString,
                response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
            )
        },
    )
    server.add_generic_rpc_handlers((router_handler, brain_handler))
    port = server.add_insecure_port("127.0.0.1:0")
    if not port:
        raise RuntimeError("operator client gRPC server did not bind a port")
    await server.start()
    try:
        yield f"127.0.0.1:{port}", servicer
    finally:
        await server.stop(0)
