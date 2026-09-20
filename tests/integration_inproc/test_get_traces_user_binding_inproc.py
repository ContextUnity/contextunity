"""BrainClient.get_traces owner binding through the in-process gRPC boundary."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk import BrainClient
from contextunity.core.sdk.clients.brain.traces import GET_TRACES_MAX_LIMIT
from contextunity.core.sdk.payload import get_str
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import JsonDict

if TYPE_CHECKING:
    from integration_inproc.trace_terminal_harness import (
        terminal_trace,
        terminal_trace_with_artifact_user,
    )
else:
    from .trace_terminal_harness import terminal_trace, terminal_trace_with_artifact_user

pytestmark = pytest.mark.inproc


def _token(token_builder: TokenBuilder, tenant_id: str, user_id: str) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "trace:read", "trace:write"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        ttl_s=3600.0,
    )


def _terminal_trace_token(token_builder: TokenBuilder, tenant_id: str, user_id: str) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("trace:read", "trace:write"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        ttl_s=3600.0,
    )


@pytest.mark.asyncio
async def test_get_traces_owner_works_and_cross_user_denied(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    tenant_id = "test-project"
    owner = BrainClient(host=brain_grpc_addr, token=_token(token_builder, tenant_id, "user-a"))
    foreign = BrainClient(host=brain_grpc_addr, token=_token(token_builder, tenant_id, "user-b"))
    try:
        bound_trace = terminal_trace(
            tenant_id=tenant_id,
            user_id="user-a",
            status="succeeded",
            agent_id="owner-agent",
            session_id="sess-1",
            graph_name="owner-graph",
        )
        bound = get_str(await owner.finalize_execution_trace(terminal_trace=bound_trace), "trace_id")
        assert bound
        foreign_trace = terminal_trace(
            tenant_id=tenant_id,
            user_id="user-b",
            status="succeeded",
            agent_id="other-agent",
            session_id="sess-1",
            graph_name="other-graph",
        )
        await foreign.finalize_execution_trace(terminal_trace=foreign_trace)

        owned = await owner.get_traces(tenant_id=tenant_id, user_id="user-a", session_id="sess-1", limit=20)
        assert [get_str(row, "id") for row in owned] == [bound]
        assert get_str(owned[0], "agent_id") == "owner-agent"
        assert get_str(owned[0], "graph_name") == "owner-graph"

        paged = await owner.get_traces(tenant_id=tenant_id, user_id="user-a", limit=1)
        assert len(paged) == 1
        assert get_str(paged[0], "id") == bound

        for limit in (0, -1, GET_TRACES_MAX_LIMIT + 1):
            with pytest.raises(ValueError, match="get_traces limit"):
                await owner.get_traces(tenant_id=tenant_id, user_id="user-a", limit=limit)

        at_max = await owner.get_traces(tenant_id=tenant_id, user_id="user-a", limit=GET_TRACES_MAX_LIMIT)
        assert [get_str(row, "id") for row in at_max] == [bound]

        with pytest.raises(
            PlatformServiceError, match=r"\[SECURITY_ERROR\] Security request denied"
        ) as cross_user_error:
            await owner.get_traces(tenant_id=tenant_id, user_id="user-b")
        assert "PERMISSION_DENIED" in str(cross_user_error.value)
        assert cross_user_error.value.details["upstream_error_code"] == "SECURITY_ERROR"
        with pytest.raises(PlatformServiceError):
            await owner.get_traces(tenant_id=tenant_id, user_id="")

        after_denied = await owner.get_traces(tenant_id=tenant_id, user_id="user-a", session_id="sess-1", limit=20)
        assert [get_str(row, "id") for row in after_denied] == [bound]
    finally:
        await owner.close()
        await foreign.close()


@pytest.mark.asyncio
async def test_terminal_artifact_user_mismatch_rejects_before_durable_finalization(
    brain_grpc_addr: str,
    monkeypatch: pytest.MonkeyPatch,
    token_builder: TokenBuilder,
) -> None:
    tenant_id = "test-project"
    trace_user_id = "user-a"
    terminal_trace = terminal_trace_with_artifact_user(
        tenant_id=tenant_id,
        trace_user_id=trace_user_id,
        artifact_user_id="user-b",
    )
    original_finalize = SqliteBrainStore.finalize_execution_trace
    finalize_calls = 0

    async def _record_finalize(storage: SqliteBrainStore, *, terminal_trace: JsonDict) -> JsonDict:
        nonlocal finalize_calls
        finalize_calls += 1
        return await original_finalize(storage, terminal_trace=terminal_trace)

    monkeypatch.setattr(SqliteBrainStore, "finalize_execution_trace", _record_finalize)
    async with BrainClient(
        host=brain_grpc_addr,
        token=_terminal_trace_token(token_builder, tenant_id, trace_user_id),
    ) as client:
        before = await client.get_traces(tenant_id=tenant_id, user_id=trace_user_id)
        with pytest.raises(PlatformServiceError) as error:
            await client.finalize_execution_trace(terminal_trace=terminal_trace)
        after = await client.get_traces(tenant_id=tenant_id, user_id=trace_user_id)

    assert "protected artifact ref does not match terminal trace identity" in str(error.value)
    assert finalize_calls == 0
    assert before == after == []
