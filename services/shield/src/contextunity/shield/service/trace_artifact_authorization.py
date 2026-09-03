"""Authorization boundary for identity-bound trace artifacts."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.authz.context import get_auth_context
from contextunity.core.tokens import ProjectBound
from grpc.aio import ServicerContext

ContextUnit = contextunit_pb2.ContextUnit
ShieldServicerContext = ServicerContext[ContextUnit, ContextUnit]
TenantResolver = Callable[[ShieldServicerContext, str], Awaitable[str]]


async def authorize_trace_artifact_binding(
    *,
    tenant_id: str,
    project_id: str,
    context: ShieldServicerContext,
    resolve_tenant_id: TenantResolver,
) -> None:
    """Bind artifact cryptography to the verified tenant and project token."""
    resolved_tenant = await resolve_tenant_id(context, tenant_id)
    auth_ctx = get_auth_context()
    token = auth_ctx.token if auth_ctx else None
    if (
        token is None
        or resolved_tenant != tenant_id
        or not isinstance(token.project_binding, ProjectBound)
        or token.project_binding.project_id != project_id
    ):
        await context.abort(
            grpc.StatusCode.PERMISSION_DENIED,
            "Trace artifact protection binding denied.",
        )
