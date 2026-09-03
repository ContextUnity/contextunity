"""Nested public raw-tool composition regressions for SecureTool."""

from __future__ import annotations

import asyncio
from typing import ClassVar

import pytest
from contextunity.core.exceptions import SecurityError
from langchain_core.tools import BaseTool
from langchain_core.tools.base import ArgsSchema

from contextunity.router.core.context import (
    get_accumulated_provenance,
    get_current_access_token,
    init_provenance_accumulator,
    reset_provenance_accumulator,
)
from contextunity.router.modules.tools.secure import SecureTool

from .secure_tool_execution_test_support import (
    ExecutionInput,
    access,
    async_invoke,
    async_run,
    execution_input,
    observe_execution,
    string_argument,
    string_list_argument,
    sync_invoke,
    sync_run,
    token,
)


class RawNestedDeniedTool(BaseTool):
    name: str = "nested_denied_execution"
    description: str = "nested denied raw tool"

    def _run(self, **kwargs: object) -> object:
        return kwargs


class RawNestedAuthorizedTool(BaseTool):
    name: str = "nested_authorized_execution"
    description: str = "nested authorized raw tool"
    args_schema: ArgsSchema | None = ExecutionInput

    def _run(self, **kwargs: object) -> object:
        return observe_execution(
            tenant_id=string_argument(kwargs, "tenant_id"),
            user_id=string_argument(kwargs, "user_id"),
            token_id=string_argument(kwargs, "token_id"),
            permissions=string_list_argument(kwargs, "permissions"),
        )


class RawNestedFailingTool(BaseTool):
    name: str = "nested_failing_execution"
    description: str = "nested raw failure cleanup"
    observed_tenants: ClassVar[tuple[str, ...]] = ()

    def _run(self, **kwargs: object) -> object:
        del kwargs
        context_token = get_current_access_token()
        if context_token is None:
            raise AssertionError("missing nested token")
        type(self).observed_tenants = context_token.allowed_tenants
        raise RuntimeError("nested implementation failure")


class RawSyncNestedCaller(BaseTool):
    name: str = "sync_nested_caller"
    description: str = "sync raw nested caller"
    nested: ClassVar[SecureTool | None] = None
    observed_tenants: ClassVar[tuple[str, ...]] = ()

    def _run(self, **kwargs: object) -> object:
        del kwargs
        context_token = get_current_access_token()
        if context_token is None:
            raise AssertionError("missing outer token")
        type(self).observed_tenants = context_token.allowed_tenants
        nested = type(self).nested
        if nested is None:
            raise AssertionError("nested tool was not configured")
        return sync_invoke(nested, execution_input())


class RawNestedCancellingTool(BaseTool):
    name: str = "nested_cancelling_execution"
    description: str = "nested raw cancellation cleanup"
    started: ClassVar[asyncio.Event | None] = None
    observed_tenants: ClassVar[tuple[str, ...]] = ()

    def _run(self, **kwargs: object) -> object:
        del kwargs
        raise AssertionError("sync execution is not expected")

    async def _arun(self, **kwargs: object) -> object:
        del kwargs
        context_token = get_current_access_token()
        if context_token is None:
            raise AssertionError("missing nested token")
        type(self).observed_tenants = context_token.allowed_tenants
        started = type(self).started
        if started is None:
            raise AssertionError("cancellation fixture was not initialized")
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable after cancellation")


class RawAsyncNestedCaller(BaseTool):
    name: str = "async_nested_caller"
    description: str = "async raw nested caller"
    nested: ClassVar[SecureTool | None] = None
    observed_tenants: ClassVar[tuple[str, ...]] = ()

    def _run(self, **kwargs: object) -> object:
        del kwargs
        raise AssertionError("sync execution is not expected")

    async def _arun(self, **kwargs: object) -> object:
        del kwargs
        context_token = get_current_access_token()
        if context_token is None:
            raise AssertionError("missing outer token")
        type(self).observed_tenants = context_token.allowed_tenants
        nested = type(self).nested
        if nested is None:
            raise AssertionError("nested tool was not configured")
        return await async_invoke(nested, {})


def secure_raw(tool: BaseTool, permission: str) -> SecureTool:
    return SecureTool.wrap(tool, permission=permission, allowed_tenants=("tenant-a",))


def nested_denied_tool() -> SecureTool:
    return secure_raw(RawNestedDeniedTool(), "tool:nested_denied_execution")


def nested_authorized_tool() -> SecureTool:
    return secure_raw(RawNestedAuthorizedTool(), "tool:nested_authorized_execution")


def nested_failing_tool() -> SecureTool:
    return secure_raw(RawNestedFailingTool(), "tool:nested_failing_execution")


def sync_nested_caller(nested: SecureTool) -> SecureTool:
    RawSyncNestedCaller.nested = nested
    return secure_raw(RawSyncNestedCaller(), "tool:sync_nested_caller")


def async_nested_caller(nested: SecureTool) -> SecureTool:
    RawAsyncNestedCaller.nested = nested
    return secure_raw(RawAsyncNestedCaller(), "tool:async_nested_caller")


@pytest.mark.asyncio
async def test_sync_wrapped_nested_unauthorized_tool_is_denied() -> None:
    try:
        with access(token(permissions=("tool:sync_nested_caller",))):
            with pytest.raises(SecurityError, match="Permission denied"):
                await async_invoke(sync_nested_caller(nested_denied_tool()), {})
    finally:
        RawSyncNestedCaller.nested = None


@pytest.mark.asyncio
async def test_sync_wrapped_nested_authorized_tool_prepares_independently() -> None:
    RawSyncNestedCaller.observed_tenants = ()
    provenance_ref = init_provenance_accumulator()
    try:
        permissions = ("tool:sync_nested_caller", "tool:nested_authorized_execution")
        parent = token(permissions=permissions)
        with access(parent):
            result = await async_invoke(sync_nested_caller(nested_authorized_tool()), {})
            assert get_current_access_token() is parent
        assert isinstance(result, str)
        fields = result.split("|")
        assert fields[:3] == ["tenant-a", "authoritative-user", "parent-token"]
        assert fields[3] == "tool:sync_nested_caller,tool:nested_authorized_execution"
        assert fields[4:] == ["tenant-a", "tool:nested_authorized_execution:read"]
        assert RawSyncNestedCaller.observed_tenants == ("tenant-a",)
        provenance = get_accumulated_provenance()
        assert "tool:sync_nested_caller:read" in provenance
        assert "tool:nested_authorized_execution:read" in provenance
    finally:
        RawSyncNestedCaller.nested = None
        reset_provenance_accumulator(provenance_ref)


@pytest.mark.asyncio
async def test_nested_wrapped_exception_restores_outer_and_nested_contexts() -> None:
    RawSyncNestedCaller.observed_tenants = ()
    RawNestedFailingTool.observed_tenants = ()
    parent = token(
        permissions=(
            "tool:sync_nested_caller",
            "tool:nested_failing_execution",
            "tool:nested_authorized_execution",
        )
    )
    try:
        with access(parent):
            with pytest.raises(RuntimeError, match="nested implementation failure"):
                await async_invoke(sync_nested_caller(nested_failing_tool()), {})
            assert get_current_access_token() is parent
        assert RawSyncNestedCaller.observed_tenants == ("tenant-a",)
        assert RawNestedFailingTool.observed_tenants == ("tenant-a",)
        with access(parent):
            assert isinstance(
                await async_invoke(sync_nested_caller(nested_authorized_tool()), {}), str
            )
    finally:
        RawSyncNestedCaller.nested = None


@pytest.mark.asyncio
async def test_nested_wrapped_cancellation_restores_outer_and_nested_contexts() -> None:
    started = asyncio.Event()
    RawNestedCancellingTool.started = started
    RawNestedCancellingTool.observed_tenants = ()
    RawAsyncNestedCaller.observed_tenants = ()
    parent = token(permissions=("tool:async_nested_caller", "tool:nested_cancelling_execution"))
    try:
        with access(parent):
            task = asyncio.create_task(
                async_invoke(
                    async_nested_caller(
                        secure_raw(RawNestedCancellingTool(), "tool:nested_cancelling_execution")
                    ),
                    {},
                )
            )
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert get_current_access_token() is parent
        assert RawAsyncNestedCaller.observed_tenants == ("tenant-a",)
        assert RawNestedCancellingTool.observed_tenants == ("tenant-a",)
    finally:
        RawAsyncNestedCaller.nested = None
        RawNestedCancellingTool.started = None


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ("invoke", "run", "ainvoke", "arun"))
async def test_nested_wrapped_different_tool_is_denied_across_public_routes(mode: str) -> None:
    try:
        with access(token(permissions=("tool:sync_nested_caller",))):
            with pytest.raises(SecurityError, match="Permission denied"):
                tool = sync_nested_caller(nested_denied_tool())
                if mode == "invoke":
                    sync_invoke(tool, {})
                elif mode == "run":
                    sync_run(tool, {})
                elif mode == "ainvoke":
                    await async_invoke(tool, {})
                else:
                    await async_run(tool, {})
    finally:
        RawSyncNestedCaller.nested = None


pytestmark = pytest.mark.ordinary
