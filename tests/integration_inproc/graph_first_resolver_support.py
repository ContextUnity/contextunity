"""Seeding and direct resolver probes for the CU-383 graph-first resolver proof."""

from __future__ import annotations

from uuid import UUID

import grpc
from contextunity.core import BrainClient, ContextToken, ContextUnit, SearchScope, contextunit_pb2
from contextunity.core.engram_resolution import BrainCellResolutionRef, ResolveEngramsByEvidenceRefsRequest

from tests.integration_inproc.brain.harness import BrainHarness
from tests.integration_inproc.graph_first_support import curate_runbook, documentation_command

ANCHOR = "w4a resolver anchor"


async def seed_tenant(
    harness: BrainHarness, *, tenant_id: str, user_id: str, values: tuple[str, ...]
) -> tuple[str, ...]:
    """Ingest one tenant-visible source per value and curate a runbook on each cell."""
    writer = harness.token(tenant=tenant_id, user_id=user_id, permissions=("brain:write",))
    curator = harness.token(tenant=tenant_id, user_id=user_id, permissions=("brain:write", "admin:write"))
    async with BrainClient(host=harness.address, token=writer, tenant_id=tenant_id) as client:
        for index in range(len(values)):
            result = await client.ingest_document(
                command=documentation_command(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    source_path=f"docs/w4a-{tenant_id}-{index}.md",
                    records={f"w4a-{tenant_id}-{index}": (ANCHOR, f"w4a-{tenant_id}-{index}")},
                    scope_path="docs.allowed",
                )
            )
            assert result.outcome == "created"
        cells = (
            await client.search_cells(
                tenant_id=tenant_id,
                query_text=ANCHOR,
                scope=SearchScope(mode="tenant"),
                limit=len(values),
                retrieval_strategy="keyword",
            )
        ).require_applied()
    assert len(cells) == len(values)
    cell_ids = tuple(cell.id for cell in cells)
    async with BrainClient(host=harness.address, token=curator, tenant_id=tenant_id) as client:
        for cell_id, markdown in zip(cell_ids, values, strict=True):
            _ = await curate_runbook(client, cell_id, markdown)
    return cell_ids


async def malformed_ref_status(harness: BrainHarness, reader: ContextToken) -> grpc.StatusCode:
    """S-W4A-MALFORMED-REF: a signed direct gRPC call, so Brain validates, not model construction."""
    malformed = ContextUnit(
        payload={
            "evidence_refs": [{"kind": "brain_cell", "id": "not-a-uuid"}],
            "scope": {"mode": "tenant"},
            "limit": 1,
        }
    ).to_protobuf(contextunit_pb2)
    async with harness.stub() as stub:
        try:
            _ = await stub.ResolveEngramsByEvidenceRefs(malformed, metadata=harness.metadata(reader))
        except grpc.aio.AioRpcError as error:
            return error.code()
    return grpc.StatusCode.OK


async def resolved_match_count(harness: BrainHarness, reader: ContextToken, *, cell_id: str, scope: SearchScope) -> int:
    """Resolve one evidence ref as ``reader`` under ``scope`` through the public SDK."""
    async with BrainClient(host=harness.address, token=reader, tenant_id="tenant-a") as client:
        response = await client.resolve_engrams_by_evidence_refs(
            ResolveEngramsByEvidenceRefsRequest(
                evidence_refs=(BrainCellResolutionRef(id=UUID(cell_id)),), scope=scope, limit=2
            )
        )
    return len(response.matches)
