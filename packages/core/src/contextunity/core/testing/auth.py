"""HMAC project-auth context and token helper for tests."""

from __future__ import annotations

from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk import identity
from contextunity.core.signing import (
    AuthBackend,
    HmacBackend,
    get_signing_backend,
    reset_signing_backend,
    set_signing_backend,
)
from contextunity.core.tokens import ContextToken, ProjectBound, TokenBuilder

from .bundle import DEFAULT_PROJECT_ID, DEFAULT_TENANT_ID


def _current_signing_backend() -> AuthBackend | None:
    try:
        return get_signing_backend()
    except ConfigurationError:
        return None


@contextmanager
def project_auth(
    *,
    project_id: str = DEFAULT_PROJECT_ID,
    secret: str,
    allowed_tenants: Sequence[str] = (DEFAULT_TENANT_ID,),
) -> Generator[TokenBuilder]:
    """Bind project identity and ``HmacBackend`` for a block, restoring prior state on exit."""
    prev_project_id = identity.get_project_id()
    prev_tenants = identity.get_allowed_tenants()
    prev_bindings = identity.get_worker_bindings()
    prev_services = identity.get_required_services()
    prev_backend = _current_signing_backend()
    try:
        identity.set_project_identity(project_id=project_id, allowed_tenants=tuple(allowed_tenants))
        set_signing_backend(HmacBackend(project_id, secret))
        yield TokenBuilder()
    finally:
        if prev_backend is None:
            reset_signing_backend()
        else:
            set_signing_backend(prev_backend)
        if prev_tenants:
            identity.set_project_identity(project_id=prev_project_id, allowed_tenants=prev_tenants)
        else:
            identity.reset_project_identity()
        identity.set_worker_bindings(prev_bindings)
        identity.set_required_services(prev_services)


def mint_project_token(
    *,
    permissions: Iterable[str],
    project_id: str | None = None,
    allowed_tenants: Iterable[str] | None = None,
    ttl_s: float = 3600.0,
    user_id: str | None = None,
    agent_id: str | None = None,
    user_namespace: str = "default",
    builder: TokenBuilder | None = None,
) -> ContextToken:
    """Mint a project-bound root token through ``TokenBuilder.mint_root``."""
    resolved_project = identity.get_project_id() if project_id is None else project_id
    resolved_tenants = identity.get_allowed_tenants() if allowed_tenants is None else tuple(allowed_tenants)
    token_builder = TokenBuilder() if builder is None else builder
    return token_builder.mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=ttl_s,
        project_binding=ProjectBound(resolved_project),
        allowed_tenants=resolved_tenants,
        user_id=user_id,
        agent_id=agent_id,
        user_namespace=user_namespace,
    )


__all__ = ["mint_project_token", "project_auth"]
