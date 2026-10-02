"""Capability, tenant, and PII resolution for secure nodes."""

from __future__ import annotations

from contextvars import Token
from typing import Callable, NamedTuple, Protocol

from contextunity.core import ContextToken
from contextunity.core.types import JsonDict

from contextunity.router.cortex.compiler.types import CompilerNodeSpec
from contextunity.router.cortex.secure_node_facade_dependencies import (
    _VALID_TOOL_BINDING_MODES,
    SecurityError,
    TokenBuilder,
    active_graph_runtime_config,
    append_provenance,
    get_current_access_token,
    get_node_config,
    is_json_dict,
    logger,
    metadata_graph_key,
    metadata_project_config,
    set_current_access_token,
)
from contextunity.router.cortex.secure_node_facade_dependencies import (
    _record_tenant_attenuation as _record_tenant_attenuation_proxy,
)
from contextunity.router.cortex.types import GraphState


def _record_tenant_attenuation(
    *,
    node_name: str,
    parent_scope: tuple[str, ...],
    child_scope: tuple[str, ...],
    token_id: str,
) -> None:
    """Append a tenant-narrowing event to the request's provenance accumulator.

    Reuses the same sink ``make_secure_node``/``SecureTool`` already write
    node and tool provenance to, so it flows into the Brain execution trace
    for free (see typed terminal trace finalization in
    ``router/service/mixins/execution/helpers.py``). No-op when the scope
    doesn't actually narrow — nothing to audit.
    """
    if set(child_scope) == set(parent_scope):
        return
    parent_str = ",".join(sorted(parent_scope)) or "-"
    child_str = ",".join(sorted(child_scope)) or "-"
    append_provenance(
        f"attenuation:{node_name}:parent={parent_str}:child={child_str}:token={token_id}"
    )


record_tenant_attenuation_impl = _record_tenant_attenuation
_record_tenant_attenuation = _record_tenant_attenuation_proxy


class _ResolvedSecurity(NamedTuple):
    """Result of scope + PII resolution for a secure node."""

    required_scopes: list[str]
    """Token permissions this node needs."""
    pii_masking: bool
    """Whether PII anonymization is active for this node."""
    effective_tenants: tuple[str, ...]
    """Narrowed tenant scope for this node (attenuated into the context token)."""


ExecuteWithToken = Callable[
    [GraphState, list[str], tuple[str, ...]],
    tuple[Token[ContextToken | None], ContextToken],
]
ResolveScopesAndPii = Callable[[GraphState], _ResolvedSecurity]


class ResolveEffectiveTenants(Protocol):
    def __call__(
        self,
        state: GraphState,
        node_name: str,
        *,
        token: ContextToken,
        node_spec: CompilerNodeSpec,
    ) -> tuple[str, ...]: ...


def build_security_helpers(
    *,
    node_name: str,
    spec: CompilerNodeSpec,
    requires_llm: bool,
    execute_tools: list[str] | None,
    service_scopes: list[str] | None,
    pii_masking: bool,
    model_secret_ref: str | None,
    pass_through_token: bool,
    resolve_node_effective_tenants: ResolveEffectiveTenants,
) -> tuple[ExecuteWithToken, ResolveScopesAndPii]:
    """Bind the original security closures to one secure-node configuration."""

    def execute_with_token(
        _state: GraphState,
        required_scopes: list[str],
        effective_tenants: tuple[str, ...],
    ) -> tuple[Token[ContextToken | None], ContextToken]:
        """Attenuate the current context token to the node's required scopes and tenant set.

        This sets the attenuated token as the active access token in the current contextvar
        context, enabling capability stripping for the duration of the node execution.

        Args:
            _state: The current LangGraph state dictionary.
            required_scopes: A list of permission scopes required by the node.
            effective_tenants: Narrowed tenant scope for this node (subset of project/graph).

        Returns:
            A tuple of (previous_tokenvar_token, new_attenuated_token).

        Raises:
            SecurityError: If the thread context lacks a valid active access token.
        """
        token = get_current_access_token()
        if not token:
            raise SecurityError(
                message=(
                    f"Node '{node_name}' cannot execute without an active ContextToken. "
                    "This indicates broken security context propagation — "
                    "the gRPC entry point must set the token before graph execution."
                ),
                node_name=node_name,
            )

        if pass_through_token:
            logger.debug("Node '%s' capability pass-through: preserving original token", node_name)
            return set_current_access_token(token), token

        logger.debug(
            "Node '%s' capability stripping: permissions=%s tenants=%s",
            node_name,
            required_scopes,
            list(effective_tenants),
        )

        project_id_raw = metadata_project_config(_state).get("project_id")
        project_id = project_id_raw if isinstance(project_id_raw, str) and project_id_raw else ""
        agent_id = f"node:{project_id}:{node_name}" if project_id else f"node:{node_name}"

        attenuated_token = TokenBuilder().attenuate(
            token,
            permissions=required_scopes,
            allowed_tenants=effective_tenants,
            agent_id=agent_id,
        )

        _record_tenant_attenuation(
            node_name=node_name,
            parent_scope=token.allowed_tenants,
            child_scope=effective_tenants,
            token_id=attenuated_token.token_id,
        )

        return set_current_access_token(attenuated_token), attenuated_token

    def _resolve_scopes_and_pii(state: GraphState) -> _ResolvedSecurity:
        """Resolve the final permission scopes and PII masking status for the node.

        Combines static parameters with dynamic configurations defined in the project
        manifest metadata. Standardizes tool execution permissions into `tool:{name}:execute`
        and `tool:{name}` formats, and adds Shield secret read scopes for LLM access.

        Args:
            state: The current graph state containing metadata and project manifest.

        Returns:
            A named tuple containing the list of required scopes and a boolean indicating
            if PII masking/anonymization is enabled.
        """
        required_scopes: list[str] = []

        dynamic_secret_ref = None
        dynamic_tool_scopes: list[str] = []
        dynamic_pii_masking = None
        actual_requires_llm = requires_llm
        project_config = metadata_project_config(state)
        graph_key = metadata_graph_key(state)

        # Resolve node-level overrides from the active graph only.
        node_cfg = get_node_config(project_config, node_name, graph_key=graph_key)
        if node_cfg:
            dynamic_secret_ref = node_cfg.get("model_secret_ref")
            dynamic_pii_masking = node_cfg.get("pii_masking")
            if "type" in node_cfg:
                actual_requires_llm = node_cfg.get("type") in ("llm", "agent")

        # Permissions stay canonical: tool:name:mode — never federated_tool: in permissions.
        # The federated distinction is a provenance/observability concern only.
        graph_runtime = active_graph_runtime_config(state)
        node_tool_bindings_raw = graph_runtime.get("node_tool_bindings", {})
        bindings_raw = (
            node_tool_bindings_raw.get(node_name, {})
            if is_json_dict(node_tool_bindings_raw)
            else {}
        )
        node_tool_bindings: JsonDict = bindings_raw if is_json_dict(bindings_raw) else {}
        if is_json_dict(node_tool_bindings):
            for tool_name, mode in node_tool_bindings.items():
                if not isinstance(mode, str) or mode not in _VALID_TOOL_BINDING_MODES:
                    raise SecurityError(
                        f"Invalid node_tool_bindings mode for tool '{tool_name}': {mode!r}"
                    )
                dynamic_tool_scopes.append(f"tool:{tool_name}:{mode}")

        actual_secret_ref = dynamic_secret_ref or model_secret_ref

        # Manifest overrides hardcoded default if provided
        if dynamic_pii_masking is not None:
            actual_pii_masking = bool(dynamic_pii_masking)
        else:
            actual_pii_masking = pii_masking

        # Add execution tools explicitly from kwargs if present (used in built-in graphs)
        if execute_tools:
            for tool in execute_tools:
                scope = f"tool:{tool}:execute"
                if scope not in dynamic_tool_scopes:
                    dynamic_tool_scopes.append(scope)

        if service_scopes:
            for scope in service_scopes:
                if scope not in required_scopes:
                    required_scopes.append(scope)

        from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
            get_active_router_censor,
        )

        if get_active_router_censor() is not None:
            for scope in ("memory:read", "trace:read"):
                if scope not in required_scopes:
                    required_scopes.append(scope)

        required_scopes.extend(dynamic_tool_scopes)
        # Grant bare tool scope — SecureTool._enforce_permission expects tool:{name}
        for scope in dynamic_tool_scopes:
            parts = scope.split(":")
            if len(parts) >= 3:
                bare_scope = f"tool:{parts[1]}"
                if bare_scope not in required_scopes:
                    required_scopes.append(bare_scope)

        token = get_current_access_token()
        if token is None:
            raise SecurityError(f"Node '{node_name}' requires a tenant-scoped token")

        effective_tenants = resolve_node_effective_tenants(
            state,
            node_name,
            token=token,
            node_spec=spec,
        )

        if actual_requires_llm:
            from contextunity.router.cortex.prompt_source import project_uses_shield_prompts

            prompt_ref = node_cfg.get("prompt_ref") or spec.get("prompt_ref")
            if (
                project_uses_shield_prompts(project_config)
                and isinstance(prompt_ref, str)
                and prompt_ref.strip()
                and "shield:secrets:read" not in required_scopes
            ):
                required_scopes.append("shield:secrets:read")

            if actual_secret_ref:
                # Per-node: Shield path = {tenant}/api_keys/{node_name}/model_secret_ref
                shield_suffix = f"{node_name}/model_secret_ref"
                required_scopes.append("shield:secrets:read")
                for tenant_id in effective_tenants:
                    required_scopes.append(
                        f"shield:secrets:read:{tenant_id}/api_keys/{shield_suffix}"
                    )
            else:
                # No per-node ref — but node needs LLM. Uses default/fallback model from policy.
                policy_raw = project_config.get("policy", {}) or {}
                policy = policy_raw if is_json_dict(policy_raw) else {}
                models_raw = policy.get("models", {}) or {}
                models_policy = models_raw if is_json_dict(models_raw) else {}
                llm_raw = models_policy.get("llm", {}) or {}
                llm_policy = llm_raw if is_json_dict(llm_raw) else {}
                default_model = llm_policy.get("default")
                fallback_raw = llm_policy.get("fallback")
                for tenant_id in effective_tenants:
                    if isinstance(default_model, str) and default_model:
                        required_scopes.append("shield:secrets:read")
                        required_scopes.append(
                            f"shield:secrets:read:{tenant_id}/api_keys/{default_model}"
                        )
                    if isinstance(fallback_raw, list):
                        for model in fallback_raw:
                            if isinstance(model, str):
                                required_scopes.append(
                                    f"shield:secrets:read:{tenant_id}/api_keys/{model}"
                                )

        if actual_pii_masking:
            required_scopes.extend(
                [
                    "privacy:anonymize",
                    "privacy:deanonymize",
                    "privacy:check_pii",
                ]
            )

        return _ResolvedSecurity(required_scopes, actual_pii_masking, effective_tenants)

    return execute_with_token, _resolve_scopes_and_pii


__all__ = ["ExecuteWithToken", "ResolveScopesAndPii", "build_security_helpers"]
