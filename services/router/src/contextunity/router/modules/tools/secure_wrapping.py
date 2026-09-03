"""Wrapped and infrastructure SecureTool construction."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from contextunity.core import get_contextunit_logger
from langchain_core.tools import BaseTool

if TYPE_CHECKING:
    from contextunity.router.modules.tools.secure import SecureTool

logger = get_contextunit_logger(__name__)


def wrap_tool(
    cls: type[SecureTool],
    tool: BaseTool,
    *,
    permission: str,
    scope: str,
    effect_policy: Literal["read_only", "effectful"],
    tenant: str,
    allowed_tenants: tuple[str, ...],
) -> SecureTool:
    if isinstance(tool, cls):
        if permission and not tool.required_permission:
            tool.required_permission = permission
        if tool.effect_policy == "effectful" and effect_policy == "read_only":
            tool.effect_policy = effect_policy
        if allowed_tenants and not tool.bound_allowed_tenants:
            tool.bound_allowed_tenants = allowed_tenants
        elif tenant and not tool.bound_tenant:
            tool.bound_tenant = tenant
        return tool
    description = tool.description or f"Wrapped tool: {tool.name}"
    effective_permission = permission or f"tool:{tool.name}"
    if tool.args_schema is not None:
        return cls(
            name=tool.name,
            description=description,
            args_schema=tool.args_schema,
            required_permission=effective_permission,
            required_scope=scope,
            effect_policy=effect_policy,
            wrapped_tool=tool,
            bound_allowed_tenants=allowed_tenants,
            bound_tenant=tenant,
        )
    return cls(
        name=tool.name,
        description=description,
        required_permission=effective_permission,
        required_scope=scope,
        effect_policy=effect_policy,
        wrapped_tool=tool,
        bound_allowed_tenants=allowed_tenants,
        bound_tenant=tenant,
    )


def mark_infrastructure_tool(cls: type[SecureTool], tool: BaseTool) -> SecureTool:
    if isinstance(tool, cls):
        tool.skip_auth = True
        logger.debug("Marked tool '%s' as infra (skip_auth=True)", tool.name)
        return tool
    secure = cls(
        name=tool.name,
        description=tool.description or f"Infra tool: {tool.name}",
        required_permission=f"infra:{tool.name}",
        wrapped_tool=tool,
        skip_auth=True,
    )
    logger.debug("Wrapped + marked tool '%s' as infra (skip_auth=True)", tool.name)
    return secure
