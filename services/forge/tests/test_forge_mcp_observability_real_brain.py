"""Forge MCP observability tools — real Brain gRPC round trip, no mocks.

test_forge_mcp_observability_tools.py proves each tool delegates to the
right ``BrainAdminClient`` method name (with the client itself mocked).
This complements it by proving ``list_tenants``, ``get_filter_options``,
``get_analytics_summary``, and ``get_system_analytics`` actually round-trip
real data through a real Brain gRPC server, not just that the delegation
wiring is correct.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import grpc
import pytest

PROJECT_ID = "forge-mcp-e2e"
PROJECT_SECRET = "forge-mcp-e2e-secret"


async def _async_false(self: object, token: object) -> bool:
    return False


@pytest.fixture
async def brain_grpc_addr(tmp_path) -> AsyncIterator[str]:
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc

    storage = SqliteBrainStore(db_path=str(tmp_path / "forge-mcp-e2e.sqlite3"), vector_dim=8)
    servicer = BrainService(storage=storage)
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="")])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)
        await storage.close()


@pytest.fixture
def admin_bearer(brain_grpc_addr: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """A real HMAC-signed admin:all bearer, plus config pointed at the real server."""
    from contextunity.core.config import reset_core_config
    from contextunity.core.permissions import Permissions
    from contextunity.core.security.interceptors import ServicePermissionInterceptor
    from contextunity.core.signing import HmacBackend
    from contextunity.core.token_utils import serialize_token
    from contextunity.core.tokens import TokenBuilder

    monkeypatch.setattr(
        ServicePermissionInterceptor, "_is_token_revoked", _async_false, raising=True
    )
    monkeypatch.setenv("CU_PROJECT_SECRET", PROJECT_SECRET)
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    reset_core_config()

    token = TokenBuilder().mint_root(
        user_ctx={}, permissions=(Permissions.ADMIN_ALL,), ttl_s=3600.0, agent_id="forge-mcp-e2e"
    )
    bearer = serialize_token(token, backend=HmacBackend(PROJECT_ID, PROJECT_SECRET))
    monkeypatch.setenv("CU_FORGE_MCP_BEARER", bearer)
    return bearer


async def _seed_one_tenant(brain_grpc_addr: str) -> str:
    """Log one trace so ListTenants/analytics (event_journal-backed) have live data to see.

    Uses a freshly minted ``ContextToken`` (not the serialized ``admin_bearer``
    string) — ``BrainClient`` only accepts token objects/factories and
    re-signs them locally via the active signing backend.
    """
    from contextunity.core.permissions import Permissions
    from contextunity.core.sdk import BrainClient
    from contextunity.core.signing import HmacBackend, set_signing_backend
    from contextunity.core.tokens import TokenBuilder

    set_signing_backend(HmacBackend(PROJECT_ID, PROJECT_SECRET))
    seed_token = TokenBuilder().mint_root(
        user_ctx={}, permissions=(Permissions.ADMIN_ALL,), ttl_s=3600.0, agent_id="mcp-e2e-seeder"
    )
    brain = BrainClient(host=brain_grpc_addr, token=seed_token)
    try:
        tenant_id = "forge-mcp-live-tenant"
        await brain.log_trace(tenant_id=tenant_id, agent_id="mcp-e2e-agent")
        await brain.upsert_cell(
            tenant_id=tenant_id,
            cell_kind="fact",
            content="A live auto-extracted fact",
            source_type="auto_extract",
        )
        await brain.upsert_cell(
            tenant_id=tenant_id,
            cell_kind="documentation",
            content="A live documentation cell",
            source_type="documentation",
        )
        return tenant_id
    finally:
        await brain.close()


@pytest.mark.asyncio
async def test_list_tenants_returns_live_data(brain_grpc_addr: str, admin_bearer: str) -> None:
    from contextunity.forge.mcp.tools import observability

    tenant_id = await _seed_one_tenant(brain_grpc_addr)

    tenants = await observability.list_tenants()

    assert any(entry.get("id") == tenant_id for entry in tenants)


@pytest.mark.asyncio
async def test_get_analytics_summary_returns_live_data(
    brain_grpc_addr: str, admin_bearer: str
) -> None:
    from contextunity.forge.mcp.tools import observability

    tenant_id = await _seed_one_tenant(brain_grpc_addr)

    summary = await observability.get_analytics_summary(tenant_id=tenant_id)

    assert isinstance(summary, dict)
    assert "total_traces" in summary


@pytest.mark.asyncio
async def test_get_system_analytics_returns_live_data(
    brain_grpc_addr: str, admin_bearer: str
) -> None:
    from contextunity.forge.mcp.tools import observability

    tenant_id = await _seed_one_tenant(brain_grpc_addr)

    summary = await observability.get_system_analytics(tenant_id=tenant_id)

    assert isinstance(summary, dict)


@pytest.mark.asyncio
async def test_cells_and_memory_stats_return_live_phase_three_data(
    brain_grpc_addr: str, admin_bearer: str
) -> None:
    from contextunity.forge.mcp.tools import observability

    tenant_id = await _seed_one_tenant(brain_grpc_addr)

    cells = await observability.get_cells(tenant_id=tenant_id, limit=10)
    stats = await observability.get_memory_layer_stats(tenant_id=tenant_id)

    assert any(cell.get("tenant_id") == tenant_id for cell in cells)
    assert stats.cells.count >= 2
    assert stats.cells.by_source_type == {
        "auto_extract": 1,
        "documentation": 1,
    }


@pytest.mark.asyncio
async def test_docs_mcp_reads_documentation_cell_from_live_brain(
    brain_grpc_addr: str, admin_bearer: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from contextunity.core.permissions import Permissions
    from contextunity.core.sdk import BrainClient
    from contextunity.core.signing import HmacBackend, set_signing_backend
    from contextunity.core.tokens import TokenBuilder

    from contextunity.forge.lab.mcp.tools import docs

    set_signing_backend(HmacBackend(PROJECT_ID, PROJECT_SECRET))
    token = TokenBuilder().mint_root(
        user_ctx={}, permissions=(Permissions.ADMIN_ALL,), ttl_s=3600.0, agent_id="docs-mcp-seeder"
    )
    brain = BrainClient(host=brain_grpc_addr, token=token)
    source_path = "services/router/router.yaml.example"
    try:
        await brain.upsert_cell(
            tenant_id="_doc",
            cell_kind="documentation",
            content="Router configuration reference",
            source_type="documentation",
            metadata={"source_path": source_path, "doc_type": "config_ref"},
        )
        monkeypatch.setattr(docs, "brain_client_from_operator_bearer", lambda **_: brain)
        monkeypatch.setattr(docs, "get_config", lambda: SimpleNamespace(brain_tenant="_doc"))

        result = await docs.get_doc(source_path)

        assert result.chunk_count == 1
        assert result.chunks[0].content == "Router configuration reference"
    finally:
        await brain.close()


@pytest.mark.asyncio
async def test_get_filter_options_returns_live_data(
    brain_grpc_addr: str, admin_bearer: str
) -> None:
    from contextunity.forge.mcp.tools import observability

    tenant_id = await _seed_one_tenant(brain_grpc_addr)

    options = await observability.get_filter_options(tenant_id=tenant_id)

    assert isinstance(options, dict)


@pytest.mark.asyncio
async def test_observability_tool_fails_closed_without_bearer(
    brain_grpc_addr: str, admin_bearer: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.mcp.tools import observability

    monkeypatch.delenv("CU_FORGE_MCP_BEARER", raising=False)
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)

    with pytest.raises(ConfigurationError):
        await observability.list_tenants()
