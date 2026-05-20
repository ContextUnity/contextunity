"""Project registry API — register, lookup, and deregister consumer projects.
Facade over ``ProjectStore``: records project ownership, tool declarations,
API keys, and signing key material in the discovery backend (Redis or in-memory).
"""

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
    """Register or update a project record in the global project registry.

    Args:
        project_id: The unique identifier of the project.
        owner_tenant: The tenant ID that owns this project.
        tools: Optional list of enabled tool names for this project.
        redis_url: Optional explicit Redis connection URL.
        project_secret: Optional project HMAC secret.
        public_key_b64: Optional Ed25519 public key base64 string.
        public_key_kid: Optional Key ID (KID) of the public key.
        api_keys: Optional mapping of service API keys.

    Returns:
        bool: True if the registration or update succeeded, False otherwise.
    """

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
    """Verify that a given tenant owns the specified project.

    Args:
        project_id: The unique identifier of the project.
        claimed_tenant: The tenant ID claiming ownership.
        redis_url: Optional explicit Redis connection URL.

    Returns:
        bool: True if the tenant is the authorized owner, False otherwise.
    """

    return get_project_store(redis_url).verify_owner(project_id, claimed_tenant)


def get_registered_projects(
    redis_url: str | None = None,
) -> list[dict[str, object]]:
    """List all registered projects for admin or dashboard introspection.

    Args:
        redis_url: Optional explicit Redis connection URL.

    Returns:
        list[dict[str, object]]: A list of registered project record dictionaries.
    """

    return get_project_store(redis_url).list_projects()


__all__ = [
    "ProjectKeyInfo",
    "ProjectRecord",
    "get_registered_projects",
    "register_project",
    "verify_project_owner",
]
