"""Authorization boundary for identity-bound trace artifacts."""

from __future__ import annotations

from collections.abc import Callable

from contextunity.core.authz.context import get_auth_context
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import ProjectBound


def authorize_trace_artifact_binding(
    *,
    tenant_id: str,
    project_id: str,
    resolve_tenant_id: Callable[[str], str],
) -> None:
    """Bind artifact cryptography to the verified tenant and project token.

    Raises:
        SecurityError: If the token is not bound to the artifact's tenant and project.
    """
    resolved_tenant = resolve_tenant_id(tenant_id)
    auth_ctx = get_auth_context()
    token = auth_ctx.token if auth_ctx else None
    if (
        token is None
        or resolved_tenant != tenant_id
        or not isinstance(token.project_binding, ProjectBound)
        or token.project_binding.project_id != project_id
    ):
        raise SecurityError("Trace artifact protection binding denied.")
