"""In-process proof that writing to the `_doc` tenant without authority is
rejected — not via a direct storage-layer test (bypasses the token check
entirely) but through the real `Upsert` gRPC RPC, the same path any real
caller would use. Rejection happens in the handler's tenant-access check,
before the ingestion pipeline ever reaches the embedder — so this test
needs no real/mocked embedding backend, unlike a successful-write test would.
"""

from __future__ import annotations

import grpc
import pytest
from contextunity.core.exceptions import PlatformServiceError

pytestmark = pytest.mark.inproc


@pytest.mark.asyncio
async def test_doc_write_without_doc_tenant_access_is_rejected(
    brain_grpc_addr: str, token_builder, monkeypatch: pytest.MonkeyPatch
):
    from contextunity.core.config import get_core_config
    from contextunity.core.sdk import BrainClient

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)

    # This token can write to its own project tenant, but was never granted
    # "_doc" in allowed_tenants — it has no documentation-write authority.
    project_token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:write",),
        allowed_tenants=("project-a",),
        ttl_s=3600.0,
    )
    client = BrainClient(host=brain_grpc_addr, token=project_token, tenant_id="_doc")

    with pytest.raises(PlatformServiceError) as exc_info:
        await client.upsert_cell(
            tenant_id="_doc",
            cell_kind="documentation",
            content="unauthorized doc write",
            source_type="documentation",
        )

    cause = exc_info.value.__cause__
    assert isinstance(cause, grpc.RpcError)
    assert cause.code() == grpc.StatusCode.PERMISSION_DENIED
    details = str(cause.details())
    assert "Tenant access denied" in details or "not in token.allowed_tenants" in details
    await client.channel.close()


@pytest.mark.asyncio
async def test_documentation_scope_allows_documentation_cell_write(
    brain_grpc_addr: str, token_builder, monkeypatch: pytest.MonkeyPatch
):
    from contextunity.core.config import get_core_config
    from contextunity.core.sdk import BrainClient

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    docs_token = token_builder.mint_root(
        user_ctx={},
        permissions=("docs:write",),
        allowed_tenants=("_doc",),
        ttl_s=3600.0,
    )
    client = BrainClient(host=brain_grpc_addr, token=docs_token, tenant_id="_doc")

    result = await client.upsert_cell(
        tenant_id="_doc",
        cell_kind="documentation",
        content="canonical documentation record",
        source_type="documentation",
        metadata={"visibility": "internal"},
    )

    assert result["tenant_id"] == "_doc"
    await client.channel.close()


@pytest.mark.asyncio
async def test_brain_read_scope_cannot_read_documentation_tenant(
    brain_grpc_addr: str, token_builder, monkeypatch: pytest.MonkeyPatch
):
    from contextunity.core.config import get_core_config
    from contextunity.core.sdk import BrainClient

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    read_token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read",),
        allowed_tenants=("_doc",),
        ttl_s=3600.0,
    )
    client = BrainClient(host=brain_grpc_addr, token=read_token, tenant_id="_doc")

    with pytest.raises(PlatformServiceError) as exc_info:
        await client.query_cells(tenant_id="_doc", query_text="documentation")

    cause = exc_info.value.__cause__
    assert isinstance(cause, grpc.RpcError)
    assert cause.code() == grpc.StatusCode.PERMISSION_DENIED
    await client.channel.close()
