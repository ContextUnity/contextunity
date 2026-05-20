"""ContextUnity SDK — Project Identity (Runtime Singleton).

After SDK bootstrap reads the manifest, project identity is cached here.
Any project code can import get_project_id() / get_tenant_id() instead of
reading env vars or Django settings.

Usage:

    from contextunity.core.sdk.identity import get_project_id, get_tenant_id

    token = ContextToken(
        token_id=f"{get_project_id()}-service",
        allowed_tenants=(get_tenant_id(),),
        ...
    )

Set by bootstrap — not meant to be called by project code directly:

    from contextunity.core.sdk.identity import set_project_identity
    set_project_identity(project_id="nszu", tenant_id="nszu")
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from contextunity.core.tokens import ContextToken

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.logging import get_contextunit_logger
from contextunity.core.sdk.types import WorkerBindings

logger = get_contextunit_logger(__name__)

_lock = threading.Lock()
_project_id: str = ""
_tenant_id: str = ""
_worker_bindings: WorkerBindings = {}
_required_services: dict[str, bool] = {}


def set_project_identity(*, project_id: str, tenant_id: str) -> None:
    """Cache project identity from manifest.

    Args:
        project_id: The unique project identifier.
        tenant_id: The tenant identifier mapping to the project.
    """
    global _project_id, _tenant_id
    with _lock:
        _project_id = project_id
        _tenant_id = tenant_id
    logger.debug("Project identity set: project_id=%s, tenant_id=%s", project_id, tenant_id)


def set_worker_bindings(bindings: WorkerBindings | None) -> None:
    """Cache compiled worker bindings from manifest bootstrap.

    Args:
        bindings: The worker bindings dictionary.
    """
    global _worker_bindings
    with _lock:
        _worker_bindings = dict(bindings or {})


def get_worker_bindings() -> WorkerBindings:
    """Get cached worker bindings compiled from the manifest.

    Returns:
        WorkerBindings: The cached worker bindings mapping.
    """
    return dict(_worker_bindings)


def set_required_services(services: dict[str, bool] | None) -> None:
    """Cache enabled service flags from manifest for Shield auto-provisioning.

    Args:
        services: Mappings of service name to enablement flag.
    """
    global _required_services
    with _lock:
        _required_services = dict(services or {})


def get_required_services() -> dict[str, bool]:
    """Get cached required services derived from manifest.

    Returns:
        dict[str, bool]: The dictionary of required services.
    """
    return dict(_required_services)


def get_project_id() -> str:
    """Get cached project ID (from manifest project.id).

    Returns:
        str: The project ID, or an empty string if bootstrap has not run yet.
    """
    return _project_id


def get_tenant_id() -> str:
    """Get cached tenant ID (from manifest project.tenant).

    Returns:
        str: The tenant ID, or an empty string if bootstrap has not run yet.
    """
    return _tenant_id


def _reset() -> None:
    """Reset identity — for testing only."""
    global _project_id, _tenant_id, _worker_bindings, _required_services
    with _lock:
        _project_id = ""
        _tenant_id = ""
        _worker_bindings = {}
        _required_services = {}


def mint_client_token(
    user_id: str | None = None, ttl_s: int = 120, extra_permissions: list[str] | None = None
) -> "ContextToken":
    """Mint a per-request ContextToken for invoking Router/Brain services.

    Automatically grants sensible defaults for a project backend making
    requests on behalf of a user within the project's own tenant boundary:
    (ROUTER_EXECUTE, GRAPH_ALL, TOOL_ALL, MEMORY_WRITE, TRACE_WRITE, PRIVACY_ALL,
    SHIELD_SECRETS_READ).

    Args:
        user_id: The ID/email of the user initiating the request.
        ttl_s: Token validity in seconds (default 2 minutes).
        extra_permissions: Optional extra permission constants to include.

    Returns:
        ContextToken: The minted ContextToken instance.

    Raises:
        ConfigurationError: If project ID is empty (bootstrap has not run).
    """
    import time

    from contextunity.core.permissions import Permissions
    from contextunity.core.tokens import ContextToken

    uid = user_id or "service"

    # Per-request client tokens carry scopes that SecureNode/SecureTool
    # will attenuate during graph execution. Each scope listed here is
    # verified by TokenBuilder.attenuate — if missing, the node raises
    # PermissionError.
    #
    # NOT included (separate service tokens used instead):
    #   brain:*            → get_brain_service_token() (read permissions)
    #   worker:*           → service-level token in client.py
    #   shield:secrets:write → bootstrap-only, never per-request
    perms = {
        Permissions.ROUTER_EXECUTE,
        Permissions.TRACE_WRITE,
        Permissions.MEMORY_WRITE,
        # SecureNode: tool bindings → SecureTool._enforce_permission
        Permissions.TOOL_ALL,
        # SecureNode: LLM key access via shield:secrets:read
        Permissions.SHIELD_SECRETS_READ,
        # SecureNode: PII masking is performed in-Router under ``privacy:*``.
        # ``secure_node`` requests ``privacy:anonymize|deanonymize|check_pii``.
        Permissions.PRIVACY_ALL,
        # Subagent spawning
        Permissions.GRAPH_ALL,
    }
    if extra_permissions:
        perms.update(extra_permissions)

    project_id = get_project_id()
    if not project_id:
        raise ConfigurationError("Cannot mint client token: project_id is empty (SDK bootstrap not run)")

    return ContextToken(
        token_id=f"{project_id}-client-{uid}",
        user_id=uid,
        permissions=tuple(perms),
        allowed_tenants=(get_tenant_id(),),
        exp_unix=time.time() + ttl_s,
    )


__all__ = [
    "get_project_id",
    "get_tenant_id",
    "get_worker_bindings",
    "get_required_services",
    "set_project_identity",
    "set_worker_bindings",
    "set_required_services",
    "mint_client_token",
]
