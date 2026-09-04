"""Public Brain admin read parity through the generated gRPC client."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import pytest
from contextunity.core import BrainClient, ContextToken, TokenBuilder
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk.payload import get_float, get_json_dict
from contextunity.core.sdk.types import TerminalTraceWire
from contextunity.core.tokens import ProjectBound
from contextunity.core.trace_inspection import TraceInspectionPage

if TYPE_CHECKING:
    from integration_inproc.trace_terminal_harness import terminal_trace
else:
    from .trace_terminal_harness import terminal_trace

pytestmark = pytest.mark.inproc

TENANT_A = "tenant-a"
TENANT_B = "tenant-b"

_ADMIN_AUTH_CASES = (
    "ListTenants",
    "AdminSearchTraces",
    "AdminGetTraceDetails",
    "AdminGetSystemAnalytics",
    "AdminGetMemoryLayerStats",
    "AdminGetFilterOptions",
    "AdminGetSessionTraces",
    "AdminGetCells",
    "AdminGetAnalyticsSummary",
)


def _client(address: str, token: ContextToken, tenant_id: str | None = None) -> BrainClient:
    return BrainClient(host=address, token=token, tenant_id=tenant_id)


def _terminal(*, tenant_id: str, status: Literal["succeeded", "failed", "cancelled"]) -> TerminalTraceWire:
    return terminal_trace(tenant_id=tenant_id, user_id="admin-parity-user", status=status)


def _trace_writer(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("trace:write",),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=(TENANT_A, TENANT_B),
        user_id="admin-parity-user",
        ttl_s=3600.0,
    )


def _scoped_admin(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(user_ctx={}, permissions=("admin:read",), allowed_tenants=(TENANT_A,), ttl_s=3600.0)


async def _seed_traces(address: str, token_builder: TokenBuilder) -> tuple[str, str, str]:
    succeeded_a = _terminal(tenant_id=TENANT_A, status="succeeded")
    failed_a = _terminal(tenant_id=TENANT_A, status="failed")
    succeeded_b = _terminal(tenant_id=TENANT_B, status="succeeded")
    async with _client(address, _trace_writer(token_builder)) as writer:
        for trace in (succeeded_a, failed_a, succeeded_b):
            await writer.finalize_execution_trace(terminal_trace=trace)
    return succeeded_a["trace_id"], failed_a["trace_id"], succeeded_b["trace_id"]


async def _seed_cells(address: str, token_builder: TokenBuilder) -> tuple[str, str]:
    cell_ids = ("10000000-0000-4000-8000-000000000001", "20000000-0000-4000-8000-000000000002")
    for tenant_id, cell_id in zip((TENANT_A, TENANT_B), cell_ids, strict=True):
        token = token_builder.mint_root(
            user_ctx={},
            permissions=("memory:write",),
            allowed_tenants=(tenant_id,),
            user_id="admin-parity-user",
            ttl_s=3600.0,
        )
        async with _client(address, token, tenant_id) as writer:
            await writer.upsert_cell(
                tenant_id=tenant_id,
                cell_id=cell_id,
                cell_kind="concept",
                content=f"admin-cell-{tenant_id}",
                user_id="admin-parity-user",
                scope_path="admin.parity",
            )
    return cell_ids


def _ids(page: TraceInspectionPage) -> set[str]:
    return {str(trace.id) for trace in page.traces}


@pytest.mark.asyncio
async def test_admin_search_returns_typed_scoped_and_global_status_filtered_pages(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    succeeded_a, failed_a, succeeded_b = await _seed_traces(brain_grpc_addr, token_builder)
    async with _client(brain_grpc_addr, _scoped_admin(token_builder), TENANT_A) as scoped:
        scoped_page = await scoped.search_trace_inspections(tenant_id=TENANT_A, status="succeeded")
    async with _client(
        brain_grpc_addr, token_builder.mint_root(user_ctx={}, permissions=("admin:all",), ttl_s=3600.0)
    ) as admin:
        global_page = await admin.search_trace_inspections(status="failed")

    assert isinstance(scoped_page, TraceInspectionPage)
    assert scoped_page.total == 1
    assert _ids(scoped_page) == {succeeded_a}
    assert isinstance(global_page, TraceInspectionPage)
    assert global_page.total == 1
    assert _ids(global_page) == {failed_a}
    assert succeeded_b not in _ids(scoped_page)


@pytest.mark.asyncio
async def test_admin_search_applies_trace_identity_filters_before_pagination(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    """The public admin gRPC seam filters one complete server-side page."""
    succeeded_a, _, _ = await _seed_traces(brain_grpc_addr, token_builder)

    async with _client(brain_grpc_addr, _scoped_admin(token_builder), TENANT_A) as scoped:
        page = await scoped.search_trace_inspections(
            tenant_id=TENANT_A,
            graph_name="inproc-trace",
            user_id="admin-parity-user",
            session_id="inproc-trace-session",
            status="succeeded",
            limit=1,
        )

    assert page.total == 1
    assert _ids(page) == {succeeded_a}


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ("graph_name", "user_id", "session_id"))
@pytest.mark.parametrize(
    "value",
    ("", " ", "\t", "\n", "x" * 257),
    ids=("blank", "space", "tab", "newline", "over-limit"),
)
async def test_admin_search_rejects_invalid_trace_identity_filters_at_grpc_boundary(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    field: str,
    value: str,
) -> None:
    """Malformed optional identity filters never reach the admin storage query."""
    async with _client(brain_grpc_addr, _scoped_admin(token_builder), TENANT_A) as scoped:
        with pytest.raises(PlatformServiceError, match="INVALID_ARGUMENT"):
            if field == "graph_name":
                await scoped.admin_search_traces(tenant_id=TENANT_A, graph_name=value)
            elif field == "user_id":
                await scoped.admin_search_traces(tenant_id=TENANT_A, user_id=value)
            else:
                await scoped.admin_search_traces(tenant_id=TENANT_A, session_id=value)


@pytest.mark.asyncio
async def test_scoped_admin_requires_correct_tenant_and_does_not_disclose_other_tenant(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    succeeded_a, _, succeeded_b = await _seed_traces(brain_grpc_addr, token_builder)
    async with _client(brain_grpc_addr, _scoped_admin(token_builder), TENANT_A) as scoped:
        accepted = await scoped.search_trace_inspections(tenant_id=TENANT_A, status="succeeded")
        with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
            await scoped.search_trace_inspections(tenant_id=TENANT_B, status="succeeded")
        with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
            await scoped.search_trace_inspections(status="succeeded")

    assert _ids(accepted) == {succeeded_a}
    assert succeeded_b not in _ids(accepted)


@pytest.mark.asyncio
async def test_missing_admin_permission_is_denied_without_mutating_durable_results(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    await _seed_traces(brain_grpc_addr, token_builder)
    admin_token = token_builder.mint_root(user_ctx={}, permissions=("admin:all",), ttl_s=3600.0)
    async with _client(brain_grpc_addr, admin_token) as admin:
        before = await admin.search_trace_inspections(status="succeeded")
        async with _client(brain_grpc_addr, _trace_writer(token_builder), TENANT_A) as denied:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await denied.search_trace_inspections(tenant_id=TENANT_A, status="succeeded")
        after = await admin.search_trace_inspections(status="succeeded")

    assert after == before


@pytest.mark.asyncio
async def test_empty_tenant_scope_is_denied_at_the_public_admin_boundary(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    token = token_builder.mint_root(user_ctx={}, permissions=("admin:read",), allowed_tenants=(), ttl_s=3600.0)

    async with _client(brain_grpc_addr, token) as admin:
        with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
            await admin.search_trace_inspections(tenant_id=TENANT_A)


@pytest.mark.asyncio
async def test_admin_search_rejects_unsupported_service_before_transport(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    async with _client(brain_grpc_addr, _scoped_admin(token_builder), TENANT_A) as admin:
        with pytest.raises(ValueError, match="unsupported by canonical Trace storage"):
            await admin.admin_search_traces(tenant_id=TENANT_A, service="router")


@pytest.mark.asyncio
async def test_admin_read_sdk_rpcs_serialize_only_the_scoped_tenant(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    succeeded_a, failed_a, succeeded_b = await _seed_traces(brain_grpc_addr, token_builder)

    async with _client(brain_grpc_addr, _scoped_admin(token_builder), TENANT_A) as admin:
        tenants = await admin.list_tenants()
        trace = await admin.get_trace_inspection(succeeded_a, tenant_id=TENANT_A)
        system_analytics = await admin.admin_get_system_analytics(tenant_id=TENANT_A)
        filters = await admin.get_filter_options(tenant_id=TENANT_A)
        session_traces = await admin.get_session_traces("inproc-trace-session", tenant_id=TENANT_A)
        analytics_summary = await admin.get_analytics_summary(tenant_id=TENANT_A)

    assert {str(tenant["id"]) for tenant in tenants} == {TENANT_A}
    assert trace is not None
    assert str(trace.id) == succeeded_a
    assert trace.tenant_id == TENANT_A
    assert system_analytics["total_traces"] == 2
    assert filters["tenant_ids"] == [TENANT_A]
    assert {str(row["id"]) for row in session_traces} == {succeeded_a, failed_a}
    assert analytics_summary["total_traces"] == 2
    assert succeeded_b not in {str(row["id"]) for row in session_traces}


@pytest.mark.asyncio
@pytest.mark.parametrize("rpc_name", _ADMIN_AUTH_CASES)
async def test_admin_read_sdk_rpcs_deny_unprivileged_calls_without_mutating_results(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    rpc_name: str,
) -> None:
    succeeded_a, _, _ = await _seed_traces(brain_grpc_addr, token_builder)
    admin_token = token_builder.mint_root(user_ctx={}, permissions=("admin:all",), ttl_s=3600.0)
    denied_token = _trace_writer(token_builder)

    async with _client(brain_grpc_addr, admin_token) as admin:
        before = await admin.get_trace_inspection(succeeded_a, tenant_id=TENANT_A)
        async with _client(brain_grpc_addr, denied_token, TENANT_A) as denied:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                if rpc_name == "ListTenants":
                    await denied.list_tenants()
                elif rpc_name == "AdminSearchTraces":
                    await denied.admin_search_traces(tenant_id=TENANT_A)
                elif rpc_name == "AdminGetTraceDetails":
                    await denied.admin_get_trace_details(succeeded_a, tenant_id=TENANT_A)
                elif rpc_name == "AdminGetSystemAnalytics":
                    await denied.admin_get_system_analytics(tenant_id=TENANT_A)
                elif rpc_name == "AdminGetMemoryLayerStats":
                    await denied.admin_get_memory_layer_stats(tenant_id=TENANT_A)
                elif rpc_name == "AdminGetFilterOptions":
                    await denied.get_filter_options(tenant_id=TENANT_A)
                elif rpc_name == "AdminGetSessionTraces":
                    await denied.get_session_traces("inproc-trace-session", tenant_id=TENANT_A)
                elif rpc_name == "AdminGetCells":
                    await denied.get_cells(tenant_id=TENANT_A)
                else:
                    await denied.get_analytics_summary(tenant_id=TENANT_A)
        after = await admin.get_trace_inspection(succeeded_a, tenant_id=TENANT_A)

    assert after == before


@pytest.mark.asyncio
async def test_admin_memory_stats_and_cells_serialize_only_the_scoped_tenant(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    cell_a, cell_b = await _seed_cells(brain_grpc_addr, token_builder)

    async with _client(brain_grpc_addr, _scoped_admin(token_builder), TENANT_A) as admin:
        layer_stats = await admin.admin_get_memory_layer_stats(tenant_id=TENANT_A)
        cells = await admin.get_cells(tenant_id=TENANT_A)

    assert get_float(get_json_dict(layer_stats, "cells"), "count") == 1.0
    assert {str(cell["id"]) for cell in cells} == {cell_a}
    assert cell_b not in {str(cell["id"]) for cell in cells}


@pytest.mark.asyncio
async def test_prune_expired_blackboard_sdk_call_is_tenant_bound_and_fail_closed(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    writer_token = token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read", "memory:write"),
        allowed_tenants=(TENANT_A,),
        user_id="admin-parity-user",
        ttl_s=3600.0,
    )
    async with _client(brain_grpc_addr, writer_token, TENANT_A) as writer:
        written = await writer.write_blackboard(
            tenant_id=TENANT_A,
            scope_path="tenanta.prunecontract",
            content={"retain": True},
        )
        assert await writer.prune_expired_blackboard(tenant_id=TENANT_A) == 0
        before = await writer.read_blackboard(ids=[str(written["id"])], tenant_id=TENANT_A)

    async with _client(brain_grpc_addr, _trace_writer(token_builder), TENANT_A) as denied:
        with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
            await denied.prune_expired_blackboard(tenant_id=TENANT_A)

    async with _client(brain_grpc_addr, writer_token, TENANT_A) as writer:
        after = await writer.read_blackboard(ids=[str(written["id"])], tenant_id=TENANT_A)

    assert after == before


@pytest.mark.asyncio
async def test_conversation_stats_sdk_call_is_tenant_bound(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    from uuid import uuid4

    memory_token = token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read", "memory:write"),
        allowed_tenants=(TENANT_A,),
        user_id="admin-parity-user",
        ttl_s=3600.0,
    )
    async with _client(brain_grpc_addr, memory_token, TENANT_A) as memory:
        record_id = uuid4()
        await memory.append_conversation_record(
            record_id=record_id,
            tenant_id=TENANT_A,
            user_id="admin-parity-user",
            session_id="inproc-trace-session",
            role="user",
            kind="message",
            content="retention contract",
            content_hash="sha256:" + sha256(b"retention contract").hexdigest(),
            source_hash="sha256:" + "b" * 64,
            graph_run_id=None,
            idempotency_key=str(record_id),
        )
        stats = await memory.get_conversation_history_stats(tenant_id=TENANT_A)

    assert stats.tenant_id == TENANT_A
    assert stats.total == 1


@pytest.mark.asyncio
async def test_denied_trace_retention_preserves_eligible_trace_readback(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    tmp_path: Path,
) -> None:
    from contextunity.brain.storage.sqlite import SqliteBrainStore

    succeeded_a, _, _ = await _seed_traces(brain_grpc_addr, token_builder)
    storage = SqliteBrainStore(db_path=str(tmp_path / "brain-inproc.sqlite3"), vector_dim=8)
    with storage.get_sqlite_connection() as db:
        _ = db.execute(
            "UPDATE execution_traces SET created_at = datetime('now', '-2 days') WHERE id = ?",
            (succeeded_a,),
        )
        db.commit()
    trace_token = token_builder.mint_root(
        user_ctx={},
        permissions=("trace:write",),
        allowed_tenants=(TENANT_A,),
        ttl_s=3600.0,
    )
    async with _client(brain_grpc_addr, _scoped_admin(token_builder), TENANT_A) as admin:
        before = await admin.get_trace_inspection(succeeded_a, tenant_id=TENANT_A)
    async with _client(brain_grpc_addr, _scoped_admin(token_builder), TENANT_A) as denied:
        with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
            await denied.apply_execution_trace_retention(tenant_id=TENANT_A, older_than_days=1)
    async with _client(brain_grpc_addr, _scoped_admin(token_builder), TENANT_A) as admin:
        after_denial = await admin.get_trace_inspection(succeeded_a, tenant_id=TENANT_A)
    async with _client(brain_grpc_addr, trace_token, TENANT_A) as writer:
        assert await writer.apply_execution_trace_retention(tenant_id=TENANT_A, older_than_days=1) == 1
    async with _client(brain_grpc_addr, _scoped_admin(token_builder), TENANT_A) as admin:
        after_retention = await admin.get_trace_inspection(succeeded_a, tenant_id=TENANT_A)

    assert before is not None
    assert after_denial == before
    assert after_retention is None
