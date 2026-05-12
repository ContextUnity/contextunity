"""Project registry public API."""

from __future__ import annotations

from .store import get_project_store
from .types import ProjectKeyInfo, ProjectRecord


def register_project(
    project_id: str,
    owner_tenant: str,
    *,
    tools: list[str] | None = None,
    redis_url: str | None = None,
    project_secret: str | None = None,
    public_key_b64: str | None = None,
    public_key_kid: str | None = None,
    api_keys: dict[str, str] | None = None,
) -> bool:
    """Register a project in the global project registry."""

    return get_project_store(redis_url).register(
        project_id,
        owner_tenant,
        tools=tools,
        project_secret=project_secret,
        public_key_b64=public_key_b64,
        public_key_kid=public_key_kid,
        api_keys=api_keys,
    )


def verify_project_owner(
    project_id: str,
    claimed_tenant: str,
    *,
    redis_url: str | None = None,
) -> bool:
    """Verify that ``claimed_tenant`` owns ``project_id``."""

    return get_project_store(redis_url).verify_owner(project_id, claimed_tenant)


def get_registered_projects(
    redis_url: str | None = None,
) -> list[dict[str, object]]:
    """List all registered projects. Used by contextunity.view admin dashboard."""

    return get_project_store(redis_url).list_projects()


__all__ = [
    "ProjectKeyInfo",
    "ProjectRecord",
    "get_registered_projects",
    "register_project",
    "verify_project_owner",
]
