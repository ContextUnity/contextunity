"""In-process authorization-order regressions for ``ExecuteDispatcher``."""

from __future__ import annotations

import contextunity.router.service.mixins.execution.dispatcher as dispatcher_module
import grpc
import pytest
from contextunity.core import ContextToken, ContextUnit, TokenBuilder
from contextunity.core.types import ContextUnitPayload, is_object_dict
from contextunity.router.cortex.dispatcher_agent.types import DispatcherState
from contextunity.router.service.shield_check import ShieldCheckResult

from tests.integration_inproc.dispatcher_authorization_support import (
    PROJECT_ID,
    TENANT_ID,
    dispatcher_state,
    execute_dispatcher,
    execution_token,
    registered_router,
)

pytestmark = pytest.mark.inproc

_FOREIGN_PROJECT_ID = "foreign-shared-tenant-project"


def _denied_token(token_builder: TokenBuilder, denial: str) -> ContextToken | None:
    if denial == "missing":
        return None
    if denial == "expired":
        return execution_token(token_builder, ttl_s=-1.0)
    if denial == "capability":
        return execution_token(token_builder, permissions=("trace:read",))
    if denial == "unknown":
        return execution_token(token_builder)
    if denial == "foreign":
        return execution_token(token_builder, project_id=_FOREIGN_PROJECT_ID)
    return execution_token(token_builder, project_id=_FOREIGN_PROJECT_ID, permissions=("admin:all",))


def _record_seams(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[list[tuple[str, str]], list[tuple[ContextToken, str | None]]]:
    """Fake Shield and dispatcher; return the Shield calls and (token, project) dispatch calls."""
    shield_calls: list[tuple[str, str]] = []
    dispatches: list[tuple[ContextToken, str | None]] = []

    async def record_shield(user_input: str, *, request_id: str = "", tenant: str = "") -> ShieldCheckResult:
        _ = request_id
        shield_calls.append((user_input, tenant))
        return ShieldCheckResult()

    async def record_dispatcher(**kwargs: object) -> DispatcherState:
        state = dispatcher_state(kwargs, trace_id="inproc-dispatcher-authority")
        metadata = kwargs.get("metadata")
        project_id = metadata.get("project_id") if is_object_dict(metadata) else None
        access_token = kwargs.get("access_token")
        assert isinstance(access_token, ContextToken)
        dispatches.append((access_token, project_id if isinstance(project_id, str) else None))
        return state

    monkeypatch.setattr(dispatcher_module, "check_user_input", record_shield)
    monkeypatch.setattr(dispatcher_module, "invoke_dispatcher", record_dispatcher)
    return shield_calls, dispatches


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("denial", "requested_project", "expected_status"),
    [
        ("missing", PROJECT_ID, grpc.StatusCode.UNAUTHENTICATED),
        ("expired", PROJECT_ID, grpc.StatusCode.UNAUTHENTICATED),
        ("capability", PROJECT_ID, grpc.StatusCode.PERMISSION_DENIED),
        ("unknown", "unregistered-project", grpc.StatusCode.FAILED_PRECONDITION),
        ("foreign", PROJECT_ID, grpc.StatusCode.UNAUTHENTICATED),
        ("shared-admin", PROJECT_ID, grpc.StatusCode.UNAUTHENTICATED),
    ],
)
async def test_execute_dispatcher_authorizes_before_shield_or_dispatch(
    denial: str,
    requested_project: str,
    expected_status: grpc.StatusCode,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Denied generated RPCs must not invoke Shield or dispatcher side effects."""
    async with registered_router(token_builder, monkeypatch) as router:
        shield_calls, dispatches = _record_seams(monkeypatch)
        with pytest.raises(grpc.aio.AioRpcError) as exc:
            await execute_dispatcher(router, requested_project, _denied_token(token_builder, denial))

    assert exc.value.code() is expected_status
    assert shield_calls == []
    assert dispatches == []


@pytest.mark.asyncio
async def test_execute_dispatcher_valid_project_runs_shield_then_dispatcher(
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The valid generated RPC keeps Shield, project, token, and dispatch wiring."""
    token = execution_token(token_builder)
    async with registered_router(token_builder, monkeypatch) as router:
        shield_calls, dispatches = _record_seams(monkeypatch)
        response = await execute_dispatcher(router, PROJECT_ID, token)
    payload: ContextUnitPayload = ContextUnit.from_protobuf(response).payload

    assert payload["messages"] == []
    assert shield_calls == [("authorization ordering probe", TENANT_ID)]
    assert [dispatched for dispatched, _ in dispatches] == [token]
    assert [project for _, project in dispatches] == [PROJECT_ID]
