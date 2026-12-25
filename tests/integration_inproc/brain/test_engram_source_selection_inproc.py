"""Real Brain RPC tests for bounded, authority-pinned Engram source selection."""

from __future__ import annotations

from datetime import timedelta

import pytest
from contextunity.core.engram_sources import SelectEngramSourcesReceipt, SelectEngramSourcesRequest

from tests.integration.brain.engram_test_support import (
    TENANT_ID,
    EdgeFixture,
    SourceCellFixture,
    create_edge,
)
from tests.integration_inproc.brain.engram_operation_support import (
    TENANT_AUDIENCE,
    engram_operation_harness,
    grant_sources,
    selection_request,
    service_client,
    set_tenant_authority,
    shared_source,
)
from tests.integration_inproc.brain.harness import BrainHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


async def _granted_graph(harness: BrainHarness) -> tuple[SourceCellFixture | EdgeFixture, ...]:
    """Grant three tenant sources and the two edges chaining them."""
    first, second, third = [await shared_source(harness) for _ in range(3)]
    edges = [
        await create_edge(
            harness.storage, tenant_id=TENANT_ID, source_cell_id=source.cell_id, target_cell_id=target.cell_id
        )
        for source, target in ((first, second), (second, third))
    ]
    granted = (first, second, third, *edges)
    await set_tenant_authority(harness)
    await grant_sources(harness, TENANT_AUDIENCE, *granted)
    return granted


def _boundary_windows(
    first: SelectEngramSourcesReceipt,
) -> tuple[SelectEngramSourcesRequest, SelectEngramSourcesRequest]:
    """Build windows ending mid-second of the first selected Cell and of the first edge."""
    cell, edge = first.cells[0], first.edges[0]
    return (
        SelectEngramSourcesRequest(
            audience=TENANT_AUDIENCE,
            accepted_at_start=cell.accepted_at - timedelta(seconds=1),
            accepted_at_end=cell.accepted_at + timedelta(milliseconds=500),
            max_source_refs=4,
        ),
        SelectEngramSourcesRequest(
            audience=TENANT_AUDIENCE,
            accepted_at_start=min(item.accepted_at for item in first.cells) - timedelta(days=1),
            accepted_at_end=edge.created_at + timedelta(milliseconds=500),
            max_source_refs=4,
        ),
    )


async def test_tenant_selection_caps_total_refs_and_includes_boundary_second_sources() -> None:
    """The budget bounds Cells plus edges, and a window ending mid-second keeps that second."""
    request = selection_request(TENANT_AUDIENCE, max_source_refs=4)
    async with engram_operation_harness() as harness:
        await _granted_graph(harness)
        async with service_client(harness, TENANT_AUDIENCE) as client:
            first = await client.select_engram_sources(request)
            assert len(first.cells) == 3
            assert len(first.edges) == 1
            assert len(first.cells) + len(first.edges) <= request.max_source_refs

            cell_window, edge_window = _boundary_windows(first)
            cell_boundary = await client.select_engram_sources(cell_window)
            edge_boundary = await client.select_engram_sources(edge_window)

    assert first.cells[0].cell_id in {cell.cell_id for cell in cell_boundary.cells}
    assert first.edges[0].edge_id in {edge.edge_id for edge in edge_boundary.edges}


async def test_tenant_selection_filters_then_reactivates_stale_grants() -> None:
    """Selection honors the current authority revision until every grant is renewed."""
    request = selection_request(TENANT_AUDIENCE, max_source_refs=4)
    async with engram_operation_harness() as harness:
        granted = await _granted_graph(harness)
        async with service_client(harness, TENANT_AUDIENCE) as client:
            current = await client.select_engram_sources(request)
            for window in _boundary_windows(current):
                await client.select_engram_sources(window)
            await set_tenant_authority(harness, expected_revision=1)
            stale = await client.select_engram_sources(request)
            await grant_sources(harness, TENANT_AUDIENCE, *granted, expected_revision=1)
            refreshed = await client.select_engram_sources(request)

    assert (len(current.cells), len(current.edges)) == (3, 1)
    assert stale.tenant_authority_revision == 2
    assert stale.cells == ()
    assert stale.edges == ()
    assert refreshed.tenant_authority_revision == 2
    assert len(refreshed.cells) == 3
    assert len(refreshed.edges) == 1
    assert len(refreshed.cells) + len(refreshed.edges) <= 4
