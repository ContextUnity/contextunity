"""Public SecureTool contract and stable LangChain integration import."""

from __future__ import annotations

from typing import ClassVar, Literal

from contextunity.core import ContextToken
from langchain_core.callbacks import CallbackManagerForToolRun
from langchain_core.runnables.config import RunnableConfig
from langchain_core.tools import BaseTool
from pydantic import ConfigDict
from typing_extensions import override

from contextunity.router.modules.tools.secure_context import (
    effective_bound_tenants,
    effective_permission,
    enforce_permission,
    inject_authoritative_context,
    prepare_execution,
    resolve_execution_tenants,
)
from contextunity.router.modules.tools.secure_execution import (
    execute_async,
    execute_sync,
)
from contextunity.router.modules.tools.secure_wrapping import (
    mark_infrastructure_tool,
    wrap_tool,
)


class SecureTool(BaseTool):
    """BaseTool whose public execution modes always run security preparation.

    SecureTool is a composition wrapper for raw ``BaseTool`` instances. Construct
    it with :meth:`wrap`; it is not a subclass extension contract.
    """

    required_permission: str = ""
    required_scope: str = "read"
    effect_policy: Literal["read_only", "effectful"] = "effectful"
    wrapped_tool: BaseTool | None = None
    skip_auth: bool = False
    bound_allowed_tenants: tuple[str, ...] = ()
    bound_tenant: str = ""

    model_config: ClassVar[ConfigDict] = ConfigDict(arbitrary_types_allowed=True)

    def _effective_permission(self) -> str:
        return effective_permission(self)

    def _effective_bound_tenants(self) -> tuple[str, ...]:
        return effective_bound_tenants(self)

    def _resolve_execution_tenants(self, token: ContextToken) -> tuple[str, ...] | None:
        return resolve_execution_tenants(self, token)

    def _enforce_permission(self) -> None:
        enforce_permission(self)

    def _inject_authoritative_context(self, kwargs: dict[str, object]) -> dict[str, object]:
        return inject_authoritative_context(self, kwargs)

    def _prepare_execution(self, kwargs: dict[str, object]):
        return prepare_execution(self, kwargs)

    def run_final(
        self,
        *args: object,
        run_manager: CallbackManagerForToolRun | None = None,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        return execute_sync(self, args, run_manager, config, kwargs)

    async def arun_final(
        self,
        *args: object,
        run_manager: CallbackManagerForToolRun | None = None,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        return await execute_async(self, args, run_manager, config, kwargs)

    def _run(
        self,
        *args: object,
        run_manager: CallbackManagerForToolRun | None = None,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        return self.run_final(*args, run_manager=run_manager, config=config, **kwargs)

    async def _arun(
        self,
        *args: object,
        run_manager: CallbackManagerForToolRun | None = None,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        return await self.arun_final(*args, run_manager=run_manager, config=config, **kwargs)

    @classmethod
    def wrap(
        cls,
        tool: BaseTool,
        *,
        permission: str = "",
        scope: str = "read",
        effect_policy: Literal["read_only", "effectful"] = "effectful",
        tenant: str = "",
        allowed_tenants: tuple[str, ...] = (),
    ) -> SecureTool:
        return wrap_tool(
            cls,
            tool,
            permission=permission,
            scope=scope,
            effect_policy=effect_policy,
            tenant=tenant,
            allowed_tenants=allowed_tenants,
        )

    @classmethod
    def mark_infra(cls, tool: BaseTool) -> SecureTool:
        return mark_infrastructure_tool(cls, tool)

    @override
    def __repr__(self) -> str:
        wrapped = f", wrapped={self.wrapped_tool.name}" if self.wrapped_tool else ""
        infra = ", infra=True" if self.skip_auth else ""
        tenant = f", tenant={self.bound_tenant!r}" if self.bound_tenant else ""
        return (
            f"SecureTool(name={self.name!r}, permission={self._effective_permission()!r}, "
            f"scope={self.required_scope!r}{wrapped}{infra}{tenant})"
        )


__all__ = ["SecureTool"]
