"""Capability stripping wrapper for LangGraph nodes.

This module provides execution sandboxing for declarative node execution.
It intercepts node invocation to:
1. Dynamically resolve and attenuate the caller's ContextToken down to the
   exact subset of permissions (scopes) required by the node's specification.
2. Verify OSS prompt integrity with HMAC signatures and route Shield-backed prompts.
3. Ensure PII anonymization is applied where requested by project policy.
4. Propagate the stripped context token using a safe contextvar lifecycle.
"""

from __future__ import annotations

import functools as functools
import inspect as inspect
from collections.abc import Set
from time import perf_counter as perf_counter

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.exceptions import SecurityError as SecurityError
from contextunity.core.tokens import TokenBuilder as TokenBuilder
from contextunity.core.types import is_json_dict as is_json_dict
from langchain_core.callbacks import dispatch_custom_event

from contextunity.router.core.context import (
    append_provenance as append_provenance,
)
from contextunity.router.core.context import (
    get_current_access_token as get_current_access_token,
)
from contextunity.router.core.context import (
    reset_current_access_token as reset_current_access_token,
)
from contextunity.router.core.context import (
    set_current_access_token as set_current_access_token,
)
from contextunity.router.cortex.compiler.state_routing import (
    STATE_TOP_LEVEL_KEYS as STATE_TOP_LEVEL_KEYS,
)
from contextunity.router.cortex.compiler.types import CompilerNodeSpec
from contextunity.router.cortex.config_resolution import (
    active_graph_runtime_config as active_graph_runtime_config,
)
from contextunity.router.cortex.config_resolution import (
    get_node_attr as get_node_attr,
)
from contextunity.router.cortex.config_resolution import (
    get_node_config as get_node_config,
)
from contextunity.router.cortex.config_resolution import (
    metadata_graph_key as metadata_graph_key,
)
from contextunity.router.cortex.config_resolution import (
    metadata_project_config as metadata_project_config,
)
from contextunity.router.cortex.events import BrainEvent
from contextunity.router.cortex.node_observation import (
    NodeExecutionObservation,
    build_node_execution_observation,
)
from contextunity.router.cortex.synapse_recorder import record_node_execution_observation
from contextunity.router.cortex.tenant_scope import resolve_node_effective_tenants
from contextunity.router.cortex.types import GraphState, NodeAction, NodeFunc, StateUpdate

logger = get_contextunit_logger(__name__)

_VALID_TOOL_BINDING_MODES = frozenset({"read", "write", "execute", "admin"})


def _record_tenant_attenuation(
    *,
    node_name: str,
    parent_scope: tuple[str, ...],
    child_scope: tuple[str, ...],
    token_id: str,
) -> None:
    from contextunity.router.cortex.secure_node_security import (
        record_tenant_attenuation_impl,
    )

    record_tenant_attenuation_impl(
        node_name=node_name,
        parent_scope=parent_scope,
        child_scope=child_scope,
        token_id=token_id,
    )


def record_tenant_attenuation_facade(
    *,
    node_name: str,
    parent_scope: tuple[str, ...],
    child_scope: tuple[str, ...],
    token_id: str,
) -> None:
    _record_tenant_attenuation(
        node_name=node_name,
        parent_scope=parent_scope,
        child_scope=child_scope,
        token_id=token_id,
    )


def valid_tool_binding_modes_facade() -> Set[str]:
    return _VALID_TOOL_BINDING_MODES


def _resolve_node_effective_tenants_proxy(
    state: GraphState,
    node_name: str,
    *,
    token: ContextToken,
    node_spec: CompilerNodeSpec,
) -> tuple[str, ...]:
    return resolve_node_effective_tenants(
        state,
        node_name,
        token=token,
        node_spec=node_spec,
    )


def _dispatch_custom_event_proxy(event_name: str, event: dict[str, BrainEvent]) -> None:
    dispatch_custom_event(event_name, event)


def _build_node_execution_observation_proxy(
    *,
    node_name: str,
    node_spec: CompilerNodeSpec,
    state: GraphState,
    token: ContextToken,
    started_at: float,
    result: StateUpdate | None,
    error: BaseException | None,
) -> NodeExecutionObservation:
    return build_node_execution_observation(
        node_name=node_name,
        node_spec=node_spec,
        state=state,
        token=token,
        started_at=started_at,
        result=result,
        error=error,
    )


async def _record_node_execution_observation_proxy(
    observation: NodeExecutionObservation,
    *,
    access_token: ContextToken,
) -> None:
    await record_node_execution_observation(observation, access_token=access_token)


def make_secure_node(
    node_name: str,
    node_func: NodeAction,
    node_spec: CompilerNodeSpec | None = None,
    *,
    requires_llm: bool = True,
    prompt_signature: str | None = None,
    _schema_tools: list[str] | None = None,
    execute_tools: list[str] | None = None,
    service_scopes: list[str] | None = None,
    pass_through_token: bool = False,
) -> NodeFunc:
    """Wrap a LangGraph node to enforce strict capability stripping and security invariants.

    Capability stripping restricts the node's active security context (via ContextToken attenuation)
    to only the permissions explicitly required by the node, such as reading specific secrets,
    invoking particular tools, or performing PII anonymization/deanonymization.

    Args:
        node_name: The name of the node in the compiled graph topology.
        node_func: The actual callable execution logic of the node.
        node_spec: Declarative specification from the project manifest containing node
            settings, such as PII masking overrides or specific secret references.
        requires_llm: Whether this node invokes a large language model. If True, automatically
            resolves the required Shield secret read permissions for the model API key.
        prompt_signature: Optional OSS HMAC signature of the prompt content.
        _schema_tools: Tool names whose schemas are visible to the node.
        execute_tools: Tool names that the node has permission to execute.
        service_scopes: Explicit platform-level scopes required for external service calls.
        pass_through_token: If True, bypasses token attenuation, allowing the node to preserve
            and propagate the original caller token without capability stripping.

    Returns:
        A wrapped async function that executes the node with attenuated permissions, integrity
        checks, PII masking rules, and custom telemetry events.

    Raises:
        SecurityError: If the token is missing, invalid, or does not contain required scopes.
        TamperDetectedError: If OSS prompt text does not match the registered HMAC signature.
    """
    # Read manifest-driven settings from node_spec (built-in graphs pass None)
    spec = node_spec or {}
    pii_masking: bool = bool(spec.get("pii_masking", True))
    model_secret_ref: str | None = spec.get("model_secret_ref")

    from contextunity.router.cortex.secure_node_execution import build_secure_wrapper
    from contextunity.router.cortex.secure_node_prompt import build_prompt_integrity_checker
    from contextunity.router.cortex.secure_node_security import build_security_helpers

    execute_with_token, resolve_scopes_and_pii = build_security_helpers(
        node_name=node_name,
        spec=spec,
        requires_llm=requires_llm,
        execute_tools=execute_tools,
        service_scopes=service_scopes,
        pii_masking=pii_masking,
        model_secret_ref=model_secret_ref,
        pass_through_token=pass_through_token,
        resolve_node_effective_tenants=_resolve_node_effective_tenants_proxy,
    )
    check_prompt_integrity = build_prompt_integrity_checker(
        node_name=node_name,
        prompt_signature=prompt_signature,
    )
    return build_secure_wrapper(
        node_name=node_name,
        node_func=node_func,
        spec=spec,
        execute_with_token=execute_with_token,
        resolve_scopes_and_pii=resolve_scopes_and_pii,
        check_prompt_integrity=check_prompt_integrity,
        dispatch_custom_event=_dispatch_custom_event_proxy,
        build_node_execution_observation=_build_node_execution_observation_proxy,
        record_node_execution_observation=_record_node_execution_observation_proxy,
    )


__all__ = ["make_secure_node"]
