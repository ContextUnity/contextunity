"""Worker-owned Brain client factory for maintenance jobs.

This module always mints the Worker service identity. A future request-scoped
forwarded-token path must use a separately named factory and must not enter this
maintenance boundary.
"""

from __future__ import annotations

from collections.abc import Iterable

from contextunity.core.authz import resolve_single_tenant_scope
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.sdk import BrainClient, RouterClient
from contextunity.core.signing.protocols import AuthBackend
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.tokens import get_brain_service_token as _get_brain_service_token
from contextunity.worker.core.tenant_gate import (
    is_reserved_worker_tenant,
    worker_tenants,
)

__all__ = [
    "ensure_brain_signing_backend",
    "bound_worker_tenant",
    "create_brain_client",
    "create_router_client",
    "resolve_brain_project_id",
    "reset_brain_signing_backend",
]

# One backend per job tenant; only configured Worker tenants are admitted.
_worker_signing_backends: dict[str, AuthBackend] = {}
_worker_brain_project_id: str | None = None


def _project_auth_from_manifest(manifest_path: str) -> tuple[str, bool]:
    """Resolve project identity and Shield selection from the canonical manifest."""
    if not manifest_path.strip():
        return "contextworker", False

    from contextunity.core.manifest.models import ContextUnityProject
    from contextunity.core.sdk.bootstrap.manifest import load_manifest

    raw = load_manifest(manifest_path)
    if raw is None:
        raise ConfigurationError(f"Worker manifest could not be loaded: {manifest_path}")
    try:
        manifest = ContextUnityProject.model_validate(raw)
    except Exception as exc:
        raise ConfigurationError(f"Worker manifest validation failed: {exc}") from exc
    shield_enabled = bool(manifest.services.shield and manifest.services.shield.enabled)
    return manifest.project.id, shield_enabled


def resolve_brain_project_id() -> str:
    """Return the project identity used by the Worker Brain credential."""
    if _worker_brain_project_id is not None:
        return _worker_brain_project_id

    from contextunity.worker.config import get_config

    project_id, _shield_enabled = _project_auth_from_manifest(get_config().manifest_path)
    return project_id


def ensure_brain_signing_backend(tenant_id: str) -> AuthBackend:
    """Return the cached Worker-owned backend for one configured job tenant.

    The first call per tenant bootstraps a backend whose Shield session allows
    exactly ``tenant_id``; process-global auth is never consulted. Raises
    ``SecurityError`` when the tenant is outside the configured Worker scope.
    """
    global _worker_brain_project_id
    backend = _worker_signing_backends.get(tenant_id)
    if backend is not None:
        return backend

    from contextunity.core.signing import configure_service_signing_backend
    from contextunity.worker.config import get_config

    config = get_config()
    if tenant_id not in config.tenant_ids:
        raise SecurityError("Worker service session tenant is outside configured scope")
    project_id, shield_enabled = _project_auth_from_manifest(config.manifest_path)
    _worker_brain_project_id = project_id
    backend = configure_service_signing_backend(
        config.security,
        project_id=project_id,
        local_mode=config.local_mode,
        shield_enabled=shield_enabled,
        shield_url=config.shield_url,
        service_name="worker",
        allowed_tenants=(tenant_id,),
        register_global=False,
    )
    _worker_signing_backends[tenant_id] = backend
    return backend


def reset_brain_signing_backend() -> None:
    """Clear every per-tenant Worker backend for config reloads and tests."""
    global _worker_brain_project_id
    _worker_signing_backends.clear()
    _worker_brain_project_id = None


def bound_worker_tenant(tenant_id: str) -> str:
    """Return one requested tenant after configured Worker scope checks."""
    requested = tenant_id.strip()
    if not requested:
        raise SecurityError("Worker orchestration requires a tenant id")

    from contextunity.worker.config import get_config

    allowed = worker_tenants(get_config().worker_tenants)
    if not allowed:
        raise SecurityError("Worker orchestration requires an explicit tenant scope")
    if is_reserved_worker_tenant(requested, allow_documentation=False):
        raise SecurityError("Worker orchestration rejects reserved tenants")
    if requested not in allowed:
        raise SecurityError("Worker orchestration tenant is outside configured scope")
    return requested


def _job_credentials(allowed_tenants: Iterable[str]) -> tuple[AuthBackend, ContextToken | None]:
    """Return the backend and optional HMAC token for exactly one job tenant."""
    tenant = resolve_single_tenant_scope(allowed_tenants, boundary="Worker service client")
    backend = ensure_brain_signing_backend(tenant)
    # A Shield backend already holds a session scoped to exactly this tenant;
    # passing another ContextToken would exchange a nested session per RPC.
    # HMAC has no service session, so it still needs a locally signed token.
    if backend.algorithm == "session_token":
        return backend, None
    token = _get_brain_service_token(
        "worker",
        allowed_tenants=(tenant,),
        project_binding=ProjectBound(resolve_brain_project_id()),
    )
    return backend, token


def create_router_client(*, host: str, allowed_tenants: Iterable[str]) -> RouterClient:
    """Create a Router client with the Worker identity for exactly one job tenant."""
    backend, token = _job_credentials(allowed_tenants)
    return RouterClient(host=host, token=token, auth_backend=backend)


def create_brain_client(*, host: str, allowed_tenants: Iterable[str]) -> BrainClient:
    """Create a maintenance client with the Worker identity for exactly one job tenant."""
    backend, token = _job_credentials(allowed_tenants)
    return BrainClient(host=host, token=token, auth_backend=backend)
