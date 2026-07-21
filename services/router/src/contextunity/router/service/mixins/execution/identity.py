"""Execution tenant, project, and token identity helpers."""

from __future__ import annotations

import dataclasses

from contextunity.core import ContextToken
from contextunity.core.exceptions import SecurityError

from contextunity.router.cortex.types import RegisteredProjectConfig
from contextunity.router.service.mixins.execution.types import ProjectConfigMap


def _resolve_tenant_id(token: ContextToken | None) -> str:
    """Derive tenant_id from token. Token is the single point of truth."""
    from contextunity.router.cortex.tenant_resolution import resolve_token_tenant

    return resolve_token_tenant(token, boundary="Execution ingress")


def _intersect_tenant_with_project(
    token: ContextToken | None,
    tenant_id: str,
    project_config: RegisteredProjectConfig,
) -> str:
    """Validate and intersect token tenant with project allowed_tenants.

    The unambiguously resolved execution tenant must be covered by the
    project's manifest allowed_tenants. This prevents multi-tenant token scope
    confusion when projects have distinct tenants.

    Args:
        token: The validated ContextToken (may be None in edge cases).
        tenant_id: The initially resolved tenant_id from token.
        project_config: The resolved project configuration from manifest.

    Returns:
        The validated tenant_id if intersection succeeds.

    Raises:
        SecurityError: If token tenant is not in project allowed_tenants.
    """
    if not token:
        raise SecurityError("Tenant intersection requires valid token")

    token_tenants = token.allowed_tenants
    if not token_tenants:
        raise SecurityError("Token has no allowed_tenants for intersection")

    # Get project allowed_tenants from manifest
    from contextunity.core.manifest.tenants import parse_allowed_tenants_field

    project_allowed_raw = project_config.get("allowed_tenants")
    project_tenants: list[str] | None = parse_allowed_tenants_field(project_allowed_raw)

    if not project_tenants:
        # Project has no explicit allowed_tenants — use project_id as default
        project_id = project_config.get("project_id")
        if isinstance(project_id, str) and project_id:
            project_tenants = [project_id]
        else:
            project_tenants = []

    if tenant_id not in project_tenants:
        raise SecurityError(
            (
                f"Token tenant scope {list(token_tenants)} not covered by "
                f"project allowed_tenants {project_tenants}. "
                f"Tenant '{tenant_id}' rejected at execution ingress."
            )
        )

    return tenant_id


def _require_project_binding(token: ContextToken | None, project_id: str) -> None:
    """Require the verified token to own the selected execution project.

    Tenant scope is an independent data boundary and may intentionally overlap
    between projects. It must therefore never authorize selection of another
    project's registered graph, callbacks, tools, or configuration.
    """
    from contextunity.core.tokens import ProjectBound

    if not project_id:
        raise SecurityError("Execution requires a non-empty registered project id")
    if token is None:
        raise SecurityError("Project-bound execution requires a valid token")
    binding = token.project_binding
    if not isinstance(binding, ProjectBound) or binding.project_id != project_id:
        raise SecurityError(
            f"Token project binding does not match execution project '{project_id}'"
        )


def resolve_dispatcher_tenant_id(tenant_id: str | None, token: ContextToken) -> str:
    """Resolve an explicit authorized tenant, or the token's sole tenant."""
    from contextunity.core.authz import resolve_token_tenant

    return resolve_token_tenant(
        token,
        requested_tenant_id=tenant_id,
        boundary="Router dispatcher",
    )


def get_registered_project_config(
    configs: ProjectConfigMap,
    tenant_id: str,
    *,
    project_id: str | None = None,
) -> RegisteredProjectConfig:
    """Resolve runtime registration store entry for execution.

    ``_project_configs`` is keyed by ``RegisterManifest`` ``project_id`` (see
    ``RegistrationMixin.RegisterManifest``). ``tenant_id`` always comes from the
    caller token (``_resolve_tenant_id``); it is never omitted.

    Lookup order:

    1. When ``project_id`` is provided (``metadata.project_id``, or parsed from
       ``agent_id`` / ``graph_name`` as ``<project_id>:<graph_key>``), use that key.
    2. Otherwise fall back to ``tenant_id``.

    The fallback is intentional for the default registration shape where
    ``tenant_id`` defaults to ``project_id`` (``get_str(bundle, "tenant_id", project_id)``).
    When a project registers with a distinct tenant, callers must supply
    ``project_id`` explicitly — tenant alone will not alias a different project key.
    """
    if project_id is not None:
        if project_id in configs:
            return configs[project_id]
        return {}
    if tenant_id in configs:
        return configs[tenant_id]
    return {}


def project_id_from_agent_id(agent_id: str | None) -> str | None:
    """Extract project id from ExecuteAgent's graph selector when present."""
    if not agent_id:
        return None
    parts = agent_id.split(":")
    if len(parts) >= 3 and parts[0] == "project":
        return parts[1] or None
    return parts[0] or None


def _project_id_from_registry_graph(resolved_graph_name: str) -> str | None:
    """Extract project id from a compiled registry graph name."""
    parts = resolved_graph_name.split(":", 2)
    if len(parts) == 3 and parts[0] == "project" and parts[1]:
        return parts[1]
    return None


def resolve_execution_project_id(*, graph_selector: str, resolved_graph_name: str) -> str:
    """Resolve the registration project id for execution and callback lookup."""
    project_id = _project_id_from_registry_graph(resolved_graph_name)
    if project_id:
        return project_id
    if graph_selector.startswith("project:"):
        project_id = project_id_from_agent_id(graph_selector)
        if project_id:
            return project_id
    raise SecurityError("Execution requires a project-qualified graph selector")


def build_execution_token(
    token: ContextToken,
    *,
    agent_id: str | None = None,
    platform: str | None = None,
) -> ContextToken:
    """Attenuate a project token for graph execution.

    Pure attenuation — NO permission augmentation.
    The root token (from bootstrap ``get_auth_metadata()`` or a verified caller
    token) carries scopes needed by SecureNode/SecureTool (tool:*,
    privacy:*, graph:*). This function only sets the agent_id for
    provenance tracking.
    """
    from contextunity.core.tokens import TokenBuilder

    # Determine the provenance identity for this execution entry
    effective_agent_id = f"agent:{agent_id}" if agent_id else None

    # If no identity to set, return token unchanged
    if not effective_agent_id and not platform:
        return token

    # For tokens without upstream provenance, inject platform origin
    # so the execution chain doesn't look orphaned.
    has_provenance = bool(getattr(token, "provenance", ()))

    if not has_provenance and platform:
        # Bootstrap provenance with platform origin, then attenuate with agent_id
        clean_platform = platform if not platform.startswith("agent:") else platform[6:]
        token = dataclasses.replace(token, provenance=(clean_platform,))

    # If the token lacks a user identity (e.g. Server-to-Server Project Key),
    # bind a per-token service identity so memory tools stay isolated without
    # collapsing all anonymous callers into one shared namespace.
    if getattr(token, "user_id", None) is None:
        token_id = getattr(token, "token_id", None)
        if isinstance(token_id, str) and token_id:
            token = dataclasses.replace(token, user_id=f"service:{token_id}")

    if effective_agent_id:
        return TokenBuilder().attenuate(
            token,
            agent_id=effective_agent_id,
        )

    return token


__all__ = [
    "_intersect_tenant_with_project",
    "_project_id_from_registry_graph",
    "_require_project_binding",
    "_resolve_tenant_id",
    "build_execution_token",
    "get_registered_project_config",
    "project_id_from_agent_id",
    "resolve_dispatcher_tenant_id",
    "resolve_execution_project_id",
]
