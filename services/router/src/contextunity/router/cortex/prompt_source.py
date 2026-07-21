"""Runtime prompt resolution for Router node executors."""

from __future__ import annotations

from contextunity.core.authz import resolve_single_tenant_scope
from contextunity.core.exceptions import PlatformServiceError, SecurityError, TamperDetectedError
from contextunity.core.types import is_json_dict

from contextunity.router.cortex.config_resolution import (
    get_node_config,
    metadata_graph_key,
    metadata_project_config,
)
from contextunity.router.cortex.tenant_scope import resolve_node_effective_tenants
from contextunity.router.cortex.types import GraphState, RegisteredProjectConfig


def project_uses_shield_prompts(project_config: RegisteredProjectConfig) -> bool:
    """Return true only when the registered project manifest enables Shield."""
    services_raw = project_config.get("services", {})
    if not is_json_dict(services_raw):
        return False
    shield_raw = services_raw.get("shield", {})
    if not is_json_dict(shield_raw):
        return False
    return shield_raw.get("enabled") is True


def shield_prompt_path(
    project_id: str,
    node_name: str,
    *,
    graph_key: str | None = None,
) -> str:
    """Return the canonical Shield path for a node prompt.

    Multi-graph (preferred)::

        {project_id}/prompts/{graph_key}/{node_name}

    Legacy single-graph / pre-alpha8 publish::

        {project_id}/prompts/{node_name}
    """
    if graph_key:
        return f"{project_id}/prompts/{graph_key}/{node_name}"
    return f"{project_id}/prompts/{node_name}"


def resolve_node_prompt(
    state: GraphState,
    node_name: str,
    fallback_prompt: object = None,
) -> str | None:
    """Resolve a node prompt from Shield when enabled, otherwise from manifest config."""
    project_config = metadata_project_config(state)
    if not project_uses_shield_prompts(project_config):
        return _coerce_prompt(fallback_prompt)

    project_id_raw = project_config.get("project_id")
    project_id = project_id_raw if isinstance(project_id_raw, str) else ""
    if not project_id:
        raise SecurityError(
            message=f"Shield prompt resolution failed on node '{node_name}': missing project_id",
            node_name=node_name,
        )

    try:
        effective_tenants = resolve_node_effective_tenants(state, node_name)
    except Exception as exc:
        raise SecurityError(
            message=f"Shield prompt resolution failed on node '{node_name}': tenant scope unavailable",
            node_name=node_name,
        ) from exc

    if not effective_tenants:
        raise SecurityError(
            message=f"Shield prompt resolution failed on node '{node_name}': empty tenant scope",
            node_name=node_name,
        )

    tenant_id = _select_prompt_tenant(state, node_name, effective_tenants)
    graph_key = metadata_graph_key(state)
    path = shield_prompt_path(project_id, node_name, graph_key=graph_key)

    try:
        from contextunity.router.service.shield_client import shield_get_secret

        # Graph-scoped when graph_key is known; flat path only for legacy single-graph.
        prompt = shield_get_secret(path, tenant_id=tenant_id)
    except PlatformServiceError as exc:
        raise TamperDetectedError(
            message=(
                f"Shield prompt resolution failed on node '{node_name}': no canonical "
                f"prompt is registered at {path!r} for tenant {tenant_id!r}"
            ),
            node_name=node_name,
            path=path,
            tenant_id=tenant_id,
        ) from exc

    prompt_text = _coerce_prompt(prompt)
    if prompt_text is None:
        raise TamperDetectedError(
            message=(
                f"Shield prompt resolution failed on node '{node_name}': no canonical "
                f"prompt is registered at {path!r} for tenant {tenant_id!r}"
            ),
            node_name=node_name,
            path=path,
            tenant_id=tenant_id,
        )
    _validate_prompt_version(
        project_config,
        node_name,
        prompt_text,
        path,
        tenant_id,
        graph_key=graph_key,
    )
    return prompt_text


def _coerce_prompt(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    return value if value else None


def _select_prompt_tenant(
    state: GraphState,
    node_name: str,
    effective_tenants: tuple[str, ...],
) -> str:
    metadata_raw = state.get("metadata", {})
    metadata = metadata_raw if is_json_dict(metadata_raw) else {}
    active_tenant_raw = metadata.get("tenant_id")
    if isinstance(active_tenant_raw, str) and active_tenant_raw:
        if active_tenant_raw not in effective_tenants:
            raise SecurityError(
                message=(
                    f"Shield prompt resolution failed on node '{node_name}': active tenant "
                    f"{active_tenant_raw!r} is outside effective tenant scope"
                ),
                node_name=node_name,
                tenant_id=active_tenant_raw,
            )
        return active_tenant_raw
    return resolve_single_tenant_scope(
        effective_tenants,
        boundary=f"Shield prompt resolution on node {node_name!r}",
    )


def _validate_prompt_version(
    project_config: RegisteredProjectConfig,
    node_name: str,
    prompt_text: str,
    path: str,
    tenant_id: str,
    *,
    graph_key: str | None = None,
) -> None:
    node_cfg = get_node_config(project_config, node_name, graph_key=graph_key)
    expected = node_cfg.get("prompt_version")
    if not isinstance(expected, str) or not expected.strip():
        raise TamperDetectedError(
            message=(
                f"Shield prompt validation failed on node '{node_name}': missing prompt_version "
                "in registered node metadata"
            ),
            node_name=node_name,
            path=path,
            tenant_id=tenant_id,
        )

    from contextunity.core.sdk.prompt_integrity import compute_prompt_version

    actual = compute_prompt_version(prompt_text)
    if actual != expected:
        raise TamperDetectedError(
            message=(
                f"Shield prompt validation failed on node '{node_name}': prompt_version mismatch "
                f"for {path!r}"
            ),
            node_name=node_name,
            path=path,
            tenant_id=tenant_id,
        )


__all__ = ["project_uses_shield_prompts", "resolve_node_prompt", "shield_prompt_path"]
