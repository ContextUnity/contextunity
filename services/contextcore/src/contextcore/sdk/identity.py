"""ContextUnity SDK — Project Identity (Runtime Singleton).

After SDK bootstrap reads the manifest, project identity is cached here.
Any project code can import get_project_id() / get_tenant_id() instead of
reading env vars or Django settings.

Usage:

    from contextcore.sdk.identity import get_project_id, get_tenant_id

    token = ContextToken(
        token_id=f"{get_project_id()}-service",
        allowed_tenants=(get_tenant_id(),),
        ...
    )

Set by bootstrap — not meant to be called by project code directly:

    from contextcore.sdk.identity import set_project_identity
    set_project_identity(project_id="nszu", tenant_id="nszu")
"""

from __future__ import annotations

import threading

from contextcore.logging import get_context_unit_logger

logger = get_context_unit_logger(__name__)

_lock = threading.Lock()
_project_id: str = ""
_tenant_id: str = ""


def set_project_identity(*, project_id: str, tenant_id: str) -> None:
    """Cache project identity from manifest. Called by bootstrap."""
    global _project_id, _tenant_id
    with _lock:
        _project_id = project_id
        _tenant_id = tenant_id
    logger.debug("Project identity set: project_id=%s, tenant_id=%s", project_id, tenant_id)


def get_project_id() -> str:
    """Get cached project ID (from manifest project.id).

    Returns empty string if bootstrap hasn't run yet.
    """
    return _project_id


def get_tenant_id() -> str:
    """Get cached tenant ID (from manifest project.tenant).

    Returns empty string if bootstrap hasn't run yet.
    """
    return _tenant_id


def _reset() -> None:
    """Reset identity — for testing only."""
    global _project_id, _tenant_id
    with _lock:
        _project_id = ""
        _tenant_id = ""


__all__ = ["get_project_id", "get_tenant_id", "set_project_identity"]
