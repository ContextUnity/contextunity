"""Security context preparation for Router secure tools."""

from __future__ import annotations

import inspect
from contextvars import Token
from typing import TYPE_CHECKING

from contextunity.core import ContextToken
from contextunity.core.exceptions import SecurityError
from contextunity.core.types import is_object_dict, is_object_list

if TYPE_CHECKING:
    from contextunity.router.modules.tools.secure import SecureTool


def effective_permission(tool: SecureTool) -> str:
    return tool.required_permission or f"tool:{tool.name}"


def effective_bound_tenants(tool: SecureTool) -> tuple[str, ...]:
    if tool.bound_allowed_tenants:
        return tool.bound_allowed_tenants
    return (tool.bound_tenant,) if tool.bound_tenant else ()


def resolve_execution_tenants(tool: SecureTool, token: ContextToken) -> tuple[str, ...] | None:
    bound = effective_bound_tenants(tool)
    if not bound:
        return None
    if not token.allowed_tenants:
        return bound
    return tuple(tenant for tenant in bound if tenant in set(token.allowed_tenants))


def enforce_permission(tool: SecureTool) -> None:
    if tool.skip_auth:
        return
    from contextunity.router.core.context import get_current_access_token

    token = get_current_access_token()
    if token is None:
        raise SecurityError(
            f"No access token — tool '{tool.name}' blocked (fail-closed). "
            f"Required permission: {effective_permission(tool)}"
        )
    bound = effective_bound_tenants(tool)
    if (
        bound
        and "admin:all" not in token.permissions
        and not set(bound).intersection(token.allowed_tenants)
    ):
        raise SecurityError(
            f"Tenant isolation: tool '{tool.name}' is bound to tenants {list(bound)}, "
            f"but token allows: {list(token.allowed_tenants)}. Cross-project access denied."
        )
    from contextunity.core.authz import authorize

    permission = effective_permission(tool)
    decision = authorize(
        token,
        tool_name=tool.name if permission.startswith("tool:") else None,
        permission=permission,
        service="router",
        tool_scope=tool.required_scope or None,
    )
    if decision.denied:
        raise SecurityError(
            f"Permission denied for tool '{tool.name}'. {decision.reason}. Required: {permission}"
        )


def _schema_field_names(schema: object) -> frozenset[str]:
    fields = getattr(schema, "model_fields", None) or getattr(schema, "__fields__", None)
    return frozenset(fields) if is_object_dict(fields) else frozenset()


def _callable_parameter_names(value: object) -> frozenset[str]:
    return frozenset(inspect.signature(value).parameters) if callable(value) else frozenset()


def inject_authoritative_context(tool: SecureTool, kwargs: dict[str, object]) -> dict[str, object]:
    if tool.skip_auth:
        return kwargs
    from contextunity.router.core.context import get_current_access_token

    token = get_current_access_token()
    if token is None:
        return kwargs
    secure_kwargs = dict(kwargs)
    keys = set(secure_kwargs)
    schema: object | None = tool.args_schema or (
        tool.wrapped_tool.args_schema if tool.wrapped_tool is not None else None
    )
    if schema is not None:
        keys.update(_schema_field_names(schema))
    elif tool.wrapped_tool is not None:
        keys.update(_callable_parameter_names(getattr(tool.wrapped_tool, "func", None)))
    if "tenant_id" in keys:
        requested = secure_kwargs.get("tenant_id")
        from contextunity.core.authz import resolve_token_tenant

        secure_kwargs["tenant_id"] = resolve_token_tenant(
            token,
            requested_tenant_id=requested if isinstance(requested, str) and requested else None,
            boundary=f"SecureTool {tool.name!r}",
        )
    if "user_id" in keys and token.user_id:
        secure_kwargs["user_id"] = token.user_id
    if "permissions" in keys:
        secure_kwargs["permissions"] = list(token.permissions)
    if "token_id" in keys:
        secure_kwargs["token_id"] = token.token_id
    return secure_kwargs


def _provenance_prefix(tool: SecureTool) -> str:
    tags = tool.tags if is_object_list(tool.tags) else []
    wrapped_tags = (
        tool.wrapped_tool.tags
        if tool.wrapped_tool is not None and is_object_list(tool.wrapped_tool.tags)
        else []
    )
    if "federated" in tags or "federated" in wrapped_tags:
        return "federated_tool"
    permission = effective_permission(tool)
    if permission.startswith("privacy:"):
        return "privacy_tool"
    return "shield_tool" if permission.startswith("shield:") else "tool"


def prepare_execution(
    tool: SecureTool, kwargs: dict[str, object]
) -> tuple[dict[str, object], Token[ContextToken | None] | None]:
    from contextunity.core.tokens import TokenBuilder

    from contextunity.router.core.context import (
        append_provenance,
        get_current_access_token,
        set_current_access_token,
    )

    enforce_permission(tool)
    secure_kwargs = inject_authoritative_context(tool, kwargs)
    token = get_current_access_token()
    token_ref: Token[ContextToken | None] | None = None
    prefix = _provenance_prefix(tool)
    mode = tool.required_scope or "execute"
    if token is not None and not tool.skip_auth:
        for permission in token.permissions:
            if permission.startswith(f"tool:{tool.name}:"):
                mode = permission.rsplit(":", 1)[-1]
                break
        try:
            narrowed = resolve_execution_tenants(tool, token)
            attenuated = TokenBuilder().attenuate(
                token,
                permissions=None,
                allowed_tenants=narrowed,
                agent_id=f"{prefix}:{tool.name}:{mode}",
            )
            if narrowed is not None and set(narrowed) != set(token.allowed_tenants):
                append_provenance(
                    f"attenuation:{tool.name}:parent_tenant_count={len(token.allowed_tenants)}:"
                    f"child_tenant_count={len(narrowed)}"
                )
            token_ref = set_current_access_token(attenuated)
        except (SecurityError, ValueError, TypeError, AttributeError) as error:
            raise SecurityError(
                f"Token attenuation failed for tool '{tool.name}': {error}. "
                "Refusing to execute with un-attenuated parent token."
            ) from error
    append_provenance(f"{prefix}:{tool.name}:{mode}")
    return secure_kwargs, token_ref
