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
    pass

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


__all__ = [
    "get_project_id",
    "get_tenant_id",
    "get_worker_bindings",
    "get_required_services",
    "set_project_identity",
    "set_worker_bindings",
    "set_required_services",
]
