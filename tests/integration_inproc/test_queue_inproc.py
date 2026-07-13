"""End-to-end checks for the reference-only acceptance boundary."""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken, TokenBuilder

pytestmark = pytest.mark.inproc


@pytest.fixture
def write_token(token_builder: TokenBuilder) -> ContextToken:
    """Token with the caller and Worker capabilities for one tenant."""
    return token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "brain:write", "brain:embed"),
        allowed_tenants=("test-project",),
        ttl_s=3600.0,
    )


@pytest.mark.asyncio
async def test_gate_off_rejects_without_job(brain_grpc_addr: str, write_token: ContextToken) -> None:
    """Disabled enrichment leaves the stored cell untouched."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=write_token)
    cell = await client.upsert_cell(
        tenant_id="test-project",
        cell_kind="document",
        content="accepted first",
        source_type="manual",
    )
    result = await client.enqueue_cell_embedding(
        tenant_id="test-project",
        cell_id=str(cell["id"]),
        content_hash=str(cell["content_hash"]),
    )
    assert result["status"] == "rejected"
    assert result["reason_code"] == "embedding_disabled"
    await client.channel.close()


@pytest.mark.asyncio
async def test_acceptance_is_idempotent_and_claimable(
    brain_grpc_addr: str,
    write_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real SDK/interceptor/storage chain accepts one durable job."""
    from contextunity.brain.core.config import get_core_config
    from contextunity.core.sdk import BrainClient

    monkeypatch.setattr(get_core_config().embedding_enrichment, "enabled", True)
    client = BrainClient(host=brain_grpc_addr, token=write_token)
    cell = await client.upsert_cell(
        tenant_id="test-project",
        cell_kind="document",
        content="accepted once",
        source_type="manual",
    )
    first = await client.enqueue_cell_embedding(
        tenant_id="test-project",
        cell_id=str(cell["id"]),
        content_hash=str(cell["content_hash"]),
    )
    second = await client.enqueue_cell_embedding(
        tenant_id="test-project",
        cell_id=str(cell["id"]),
        content_hash=str(cell["content_hash"]),
    )
    assert first["accepted"] is True
    assert second["accepted"] is False
    jobs = await client.claim_cell_embedding_jobs(tenant_id="test-project", limit=1)
    job = next(iter(jobs), None)
    assert job is not None
    assert job["job_id"] == first["job_id"]
    await client.channel.close()
