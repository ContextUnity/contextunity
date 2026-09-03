"""Public raw-tool composition regressions for SecureTool execution."""

from __future__ import annotations

import asyncio
from typing import ClassVar

import pytest
from contextunity.core.exceptions import SecurityError
from langchain_core.tools import BaseTool
from langchain_core.tools.base import ArgsSchema
from pydantic import ValidationError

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
    assert_prepared_execution,
    async_invoke,
    async_run,
    execution_input,
    observe_execution,
    sync_invoke,
    sync_run,
    token,
)


class RawWrappedTool(BaseTool):
    name: str = "wrapped_execution"
    description: str = "raw tool wrapped by SecureTool"
    args_schema: ArgsSchema | None = ExecutionInput

    def _run(
        self,
        tenant_id: str = "",
        user_id: str = "",
        token_id: str = "",
        permissions: list[str] | None = None,
        **kwargs: object,
    ) -> str:
        del kwargs
        return observe_execution(
            tenant_id=tenant_id, user_id=user_id, token_id=token_id, permissions=permissions or []
        )

    async def _arun(
        self,
        tenant_id: str = "",
        user_id: str = "",
        token_id: str = "",
        permissions: list[str] | None = None,
    ) -> str:
        return observe_execution(
            tenant_id=tenant_id, user_id=user_id, token_id=token_id, permissions=permissions or []
        )


class SyncOnlyRawTool(BaseTool):
    name: str = "sync_wrapped_execution"
    description: str = "sync-only raw tool wrapped by SecureTool"
    args_schema: ArgsSchema | None = ExecutionInput

    def _run(
        self,
        tenant_id: str = "",
        user_id: str = "",
        token_id: str = "",
        permissions: list[str] | None = None,
        **kwargs: object,
    ) -> str:
        del kwargs
        return observe_execution(
            tenant_id=tenant_id, user_id=user_id, token_id=token_id, permissions=permissions or []
        )


class FailingRawTool(BaseTool):
    name: str = "failing_wrapped_execution"
    description: str = "raw failure cleanup regression"
    observed_tenants: ClassVar[tuple[str, ...]] = ()

    def _run(self, **kwargs: object) -> object:
        del kwargs
        current_token = get_current_access_token()
        if current_token is None:
            raise AssertionError("missing access token")
        type(self).observed_tenants = current_token.allowed_tenants
        raise RuntimeError("implementation failure")


class CancellingRawTool(BaseTool):
    name: str = "cancelling_wrapped_execution"
    description: str = "raw cancellation cleanup regression"
    started: ClassVar[asyncio.Event | None] = None
    observed_tenants: ClassVar[tuple[str, ...]] = ()

    def _run(self, **kwargs: object) -> object:
        del kwargs
        raise AssertionError("sync execution is not expected")

    async def _arun(self, **kwargs: object) -> object:
        del kwargs
        current_token = get_current_access_token()
        if current_token is None:
            raise AssertionError("missing access token")
        type(self).observed_tenants = current_token.allowed_tenants
        started = type(self).started
        if started is None:
            raise AssertionError("cancellation fixture was not initialized")
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable after cancellation")


def wrapped_tool() -> SecureTool:
    return SecureTool.wrap(
        RawWrappedTool(), permission="tool:wrapped_execution", allowed_tenants=("tenant-a",)
    )


def sync_only_wrapped_tool() -> SecureTool:
    return SecureTool.wrap(
        SyncOnlyRawTool(), permission="tool:sync_wrapped_execution", allowed_tenants=("tenant-a",)
    )


def failing_wrapped_tool() -> SecureTool:
    return SecureTool.wrap(
        FailingRawTool(), permission="tool:failing_wrapped_execution", allowed_tenants=("tenant-a",)
    )


def cancelling_wrapped_tool() -> SecureTool:
    return SecureTool.wrap(
        CancellingRawTool(),
        permission="tool:cancelling_wrapped_execution",
        allowed_tenants=("tenant-a",),
    )


def test_invoke_prepares_wrapped_raw_tool_and_records_receipt() -> None:
    provenance_ref = init_provenance_accumulator()
    try:
        with access(token(permissions=("tool:wrapped_execution",))):
            result = sync_invoke(wrapped_tool(), execution_input())
        assert_prepared_execution(result, "wrapped_execution")
        provenance = get_accumulated_provenance()
        assert "tool:wrapped_execution:read" in provenance
        assert any(
            isinstance(item, str) and item.startswith("attenuation:wrapped_execution:")
            for item in provenance
        )
    finally:
        reset_provenance_accumulator(provenance_ref)


@pytest.mark.asyncio
async def test_ainvoke_prepares_wrapped_raw_tool_and_records_receipt() -> None:
    provenance_ref = init_provenance_accumulator()
    try:
        with access(token(permissions=("tool:wrapped_execution",))):
            result = await async_invoke(wrapped_tool(), execution_input())
        assert_prepared_execution(result, "wrapped_execution")
        provenance = get_accumulated_provenance()
        assert "tool:wrapped_execution:read" in provenance
        assert any(
            isinstance(item, str) and item.startswith("attenuation:wrapped_execution:")
            for item in provenance
        )
    finally:
        reset_provenance_accumulator(provenance_ref)


def test_invoke_denial_prevents_wrapped_raw_execution() -> None:
    with access(token(permissions=("tool:other",))):
        with pytest.raises(SecurityError, match="Permission denied"):
            sync_invoke(wrapped_tool(), {"tenant_id": "tenant-a"})


@pytest.mark.asyncio
async def test_ainvoke_denial_prevents_wrapped_raw_execution() -> None:
    with access(token(permissions=("tool:other",))):
        with pytest.raises(SecurityError, match="Permission denied"):
            await async_invoke(wrapped_tool(), {"tenant_id": "tenant-a"})


def test_invoke_rejects_invalid_wrapped_raw_input_schema() -> None:
    with access(token(permissions=("tool:wrapped_execution",))):
        with pytest.raises(ValidationError):
            sync_invoke(wrapped_tool(), {"tenant_id": ["not-a-string"]})


def test_run_prepares_wrapped_raw_tool() -> None:
    with access(token(permissions=("tool:wrapped_execution",))):
        result = sync_run(wrapped_tool(), execution_input())
    assert_prepared_execution(result, "wrapped_execution")


@pytest.mark.asyncio
async def test_arun_prepares_wrapped_raw_tool() -> None:
    with access(token(permissions=("tool:wrapped_execution",))):
        result = await async_run(wrapped_tool(), execution_input())
    assert_prepared_execution(result, "wrapped_execution")


@pytest.mark.asyncio
async def test_arun_falls_back_to_sync_wrapped_raw_tool() -> None:
    with access(token(permissions=("tool:sync_wrapped_execution",))):
        result = await async_run(sync_only_wrapped_tool(), execution_input())
    assert_prepared_execution(result, "sync_wrapped_execution")


def test_wrapped_raw_failure_resets_attenuated_context() -> None:
    parent = token(permissions=("tool:failing_wrapped_execution",))
    FailingRawTool.observed_tenants = ()
    with access(parent):
        with pytest.raises(RuntimeError, match="implementation failure"):
            sync_invoke(failing_wrapped_tool(), {})
        assert get_current_access_token() is parent
    assert FailingRawTool.observed_tenants == ("tenant-a",)


@pytest.mark.asyncio
async def test_wrapped_raw_cancellation_resets_attenuated_context() -> None:
    parent = token(permissions=("tool:cancelling_wrapped_execution",))
    started = asyncio.Event()
    CancellingRawTool.started = started
    CancellingRawTool.observed_tenants = ()
    try:
        with access(parent):
            task = asyncio.create_task(async_invoke(cancelling_wrapped_tool(), {}))
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert get_current_access_token() is parent
        assert CancellingRawTool.observed_tenants == ("tenant-a",)
    finally:
        CancellingRawTool.started = None


pytestmark = pytest.mark.ordinary
