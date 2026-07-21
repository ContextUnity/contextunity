"""Per-request execution input and callback preparation."""

from __future__ import annotations

from typing import TypeGuard

from contextunity.core import ContextToken
from contextunity.core.exceptions import SecurityError
from contextunity.core.types import JsonDict
from contextunity.core.types import is_json_dict as _is_json_dict
from contextunity.core.types import is_object_list as _is_object_list
from langchain_core.callbacks.base import BaseCallbackHandler

from contextunity.router.cortex.types import RegisteredProjectConfig
from contextunity.router.modules.observability.auto_tracer import (
    BrainAutoTracer as _BrainAutoTracer,
)
from contextunity.router.service.mixins.execution.identity import (
    _intersect_tenant_with_project as _identity_intersect_tenant_with_project,
)
from contextunity.router.service.mixins.execution.identity import (
    _require_project_binding as _identity_require_project_binding,
)
from contextunity.router.service.mixins.execution.identity import (
    get_registered_project_config as _identity_get_registered_project_config,
)
from contextunity.router.service.mixins.execution.identity import (
    project_id_from_agent_id as _identity_project_id_from_agent_id,
)
from contextunity.router.service.mixins.execution.metadata_helpers import (
    execution_metadata_from_payload as _execution_metadata_from_payload,
)
from contextunity.router.service.mixins.execution.types import (
    ExecutionContext,
    ExecutionMetadata,
    ProjectConfigMap,
)
from contextunity.router.service.payloads import ExecuteAgentPayload


def get_registered_project_config(
    configs: ProjectConfigMap,
    tenant_id: str,
    *,
    project_id: str | None = None,
) -> RegisteredProjectConfig:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    resolver = helpers.get_registered_project_config
    if resolver is get_registered_project_config:
        resolver = _identity_get_registered_project_config
    return resolver(configs, tenant_id, project_id=project_id)


def project_id_from_agent_id(agent_id: str | None) -> str | None:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    resolver = helpers.project_id_from_agent_id
    if resolver is project_id_from_agent_id:
        resolver = _identity_project_id_from_agent_id
    return resolver(agent_id)


def _require_project_binding(token: ContextToken | None, project_id: str) -> None:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    resolver = helpers._require_project_binding
    if resolver is _require_project_binding:
        resolver = _identity_require_project_binding
    resolver(token, project_id)


def _intersect_tenant_with_project(
    token: ContextToken | None,
    tenant_id: str,
    project_config: RegisteredProjectConfig,
) -> str:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    resolver = helpers._intersect_tenant_with_project
    if resolver is _intersect_tenant_with_project:
        resolver = _identity_intersect_tenant_with_project
    return resolver(token, tenant_id, project_config)


def is_json_dict(value: object) -> TypeGuard[JsonDict]:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    guard = helpers.is_json_dict
    if guard is is_json_dict:
        guard = _is_json_dict
    return guard(value)


def is_object_list(value: object) -> TypeGuard[list[object]]:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    guard = helpers.is_object_list
    if guard is is_object_list:
        guard = _is_object_list
    return guard(value)


def execution_metadata_from_payload(metadata: JsonDict) -> ExecutionMetadata:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    resolver = helpers.execution_metadata_from_payload
    if resolver is execution_metadata_from_payload:
        resolver = _execution_metadata_from_payload
    return resolver(metadata)


def BrainAutoTracer() -> _BrainAutoTracer:
    """Create the tracer selected through the legacy facade."""
    from contextunity.router.service.mixins.execution import helpers

    tracer_factory = helpers.BrainAutoTracer
    if tracer_factory is BrainAutoTracer:
        tracer_factory = _BrainAutoTracer
    return tracer_factory()


def prepare_execution(
    params: ExecuteAgentPayload,
    tenant_id: str,
    token: ContextToken,
    tenant_configs: ProjectConfigMap,
) -> ExecutionContext:
    """Prepare execution input, metadata, and callbacks."""
    project_config = get_registered_project_config(
        tenant_configs,
        tenant_id,
        project_id=project_id_from_agent_id(params.agent_id),
    )

    project_id = project_config.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        raise SecurityError("Execution requires a resolved registered project")
    _require_project_binding(token, project_id)

    # Validate token tenant intersection with project allowed_tenants
    # to prevent multi-tenant token scope confusion when projects have
    # distinct ``allowed_tenants`` in the manifest.
    effective_tenant_id = _intersect_tenant_with_project(token, tenant_id, project_config)
    # Use the intersected tenant (may differ if token has multiple valid tenants)
    tenant_id = effective_tenant_id

    execution_input = dict(params.input)
    metadata_raw = execution_input.get("metadata")
    metadata = (
        execution_metadata_from_payload(metadata_raw)
        if is_json_dict(metadata_raw)
        else ExecutionMetadata()
    )

    metadata["tenant_id"] = tenant_id
    metadata["agent_id"] = params.agent_id or ""
    metadata["platform"] = str(metadata.get("platform") or "grpc")

    # Propagate tool allow/deny lists from graph input into trace metadata
    for _tools_field in ("allowed_tools", "denied_tools"):
        if _tools_field not in metadata:
            _tools_val = execution_input.get(_tools_field)
            if is_object_list(_tools_val):
                metadata[_tools_field] = [item for item in _tools_val if isinstance(item, str)]

    # Fully intact config for the graph runtime
    metadata["project_config"] = project_config

    execution_input["metadata"] = metadata

    effective_user_id = getattr(token, "user_id", None) if token else None

    if effective_user_id:
        metadata["user_id"] = effective_user_id

    auto_tracer = BrainAutoTracer()
    callbacks: list[BaseCallbackHandler] = [auto_tracer]

    return ExecutionContext(execution_input, metadata, effective_user_id, callbacks, auto_tracer)


__all__ = ["prepare_execution"]
