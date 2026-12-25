"""Shared harness, request, and seed builders for ``RetrieveContext`` transport tests."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from uuid import UUID

from contextunity.brain.core.config import get_core_config
from contextunity.brain.core.config.main import CellEdgesConfig, EngramsConfig
from contextunity.brain.engrams.view import EngramViewPolicySettings, build_engram_view
from contextunity.core import SearchScope
from contextunity.core.context_retrieval import RetrieveContextBudget, RetrieveContextRequest, RetrieveContextResult
from contextunity.core.engram_view import EngramViewIndex
from contextunity.core.engrams import EngramRecord
from contextunity.core.permissions import Permissions

from services.brain.tests.engram_evidence_test_support import TENANT_ID, USER_ID, engram_command, source_cell
from tests.integration_inproc.brain.harness import BrainHarness

_PROJECT_ID = "platform"


@asynccontextmanager
async def retrieval_harness(*, search_enabled: bool = True) -> AsyncGenerator[BrainHarness]:
    """Serve Brain with Engrams and CellEdges enabled and an explicit SearchCells gate."""
    base = get_core_config()
    search_cells = base.search_cells.model_copy(update={"enabled": search_enabled})
    async with BrainHarness(
        config=base.model_copy(update={"search_cells": search_cells}),
        cell_edges=CellEdgesConfig(enabled=True),
        engrams=EngramsConfig(enabled=True),
    ) as harness:
        yield harness


def context_request(*, byte_cap: int = 65_536, scope: SearchScope | None = None) -> RetrieveContextRequest:
    return RetrieveContextRequest(
        query_text="operator-approved source material",
        scope=scope or SearchScope(mode="tenant"),
        budget=RetrieveContextBudget(
            max_keyword_cells=10,
            max_semantic_cells=0,
            max_engrams=5,
            max_graph_hops=1,
            max_facts=5,
            max_context_bytes=byte_cap,
        ),
    )


async def retrieve(
    harness: BrainHarness, request: RetrieveContextRequest | None = None, *, user_id: str = USER_ID
) -> RetrieveContextResult:
    """Call RetrieveContext through the SDK as one signed ``brain:read`` user."""
    async with harness.client(
        tenant=TENANT_ID, permissions=(Permissions.BRAIN_READ,), project_id=_PROJECT_ID, user_id=user_id
    ) as reader:
        return await reader.retrieve_context(request or context_request())


async def curate_parent(
    harness: BrainHarness, cell_id: UUID, *, markdown: str, tenant_id: str = TENANT_ID, user_id: str = USER_ID
) -> EngramRecord:
    """Curate one Engram through the SDK against an existing source Cell."""
    async with harness.client(tenant=tenant_id, role="curator", project_id=_PROJECT_ID, user_id=user_id) as writer:
        return await writer.curate_engram(engram_command(cell_id, markdown=markdown))


async def seed_parent(harness: BrainHarness, *, markdown: str) -> EngramRecord:
    """Create a source in ``tenant.docs`` and curate one Engram over it."""
    source = await source_cell(harness.storage, scope_path="tenant.docs")
    return await curate_parent(harness, source.cell_id, markdown=markdown)


def servable_view(parent: EngramRecord) -> EngramViewIndex:
    """Build the canonical View of a parent under permissive bounds."""
    view = build_engram_view(
        parent,
        EngramViewPolicySettings(enabled=True, max_index_bytes=65_536, max_sections=16, max_fidelity_delta=100),
    )
    if view is None:
        raise ValueError("parent Engram is too small for a View")
    return view
