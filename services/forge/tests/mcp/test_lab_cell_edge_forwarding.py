"""Lab cell-edge forwarding contracts."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from contextunity.core.cell_edges import CellGraphTraversal, TraverseCellGraphInput
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.search_cells import SearchScope

from contextunity.forge.lab.mcp.tools import cell_edges


def _request() -> TraverseCellGraphInput:
    return TraverseCellGraphInput(
        tenant_id="tenant-a",
        entrypoint_ids=(uuid4(),),
        scope=SearchScope(mode="tenant"),
        max_hops=1,
        limit=10,
    )


@pytest.mark.asyncio
async def test_cell_edge_traversal_preserves_typed_and_unexpected_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = TraverseCellGraphInput(
        tenant_id="tenant-a",
        entrypoint_ids=(uuid4(),),
        scope=SearchScope(mode="tenant"),
        max_hops=1,
        limit=10,
    )
    typed = ConfigurationError("operator bearer is unavailable")

    def fail_typed(*, label: str) -> None:
        assert label == "cell-edges"
        raise typed

    monkeypatch.setattr(cell_edges, "brain_client_from_operator_bearer", fail_typed)
    with pytest.raises(ConfigurationError) as typed_result:
        await cell_edges.traverse_cell_graph(request)
    assert typed_result.value is typed

    unexpected = RuntimeError("programming defect")

    def fail_unexpected(*, label: str) -> None:
        assert label == "cell-edges"
        raise unexpected

    monkeypatch.setattr(cell_edges, "brain_client_from_operator_bearer", fail_unexpected)
    with pytest.raises(RuntimeError) as unexpected_result:
        await cell_edges.traverse_cell_graph(request)
    assert unexpected_result.value is unexpected


@pytest.mark.asyncio
async def test_cell_edge_traversal_forwards_typed_result_and_closes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = _request()
    expected = CellGraphTraversal(nodes=(), edges=(), truncated=False)

    class Brain:
        def __init__(self) -> None:
            self.received: TraverseCellGraphInput | None = None
            self.close_count = 0

        async def close(self) -> None:
            self.close_count += 1

        async def traverse_cell_graph(self, received: TraverseCellGraphInput) -> CellGraphTraversal:
            self.received = received
            return expected

    brain = Brain()

    def open_brain(*, label: str) -> Brain:
        assert label == "cell-edges"
        return brain

    monkeypatch.setattr(cell_edges, "brain_client_from_operator_bearer", open_brain)

    assert await cell_edges.traverse_cell_graph(request) is expected
    assert brain.received is request
    assert brain.close_count == 1


@pytest.mark.asyncio
async def test_cell_edge_traversal_cancellation_closes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = asyncio.Event()

    class Brain:
        def __init__(self) -> None:
            self.close_count = 0

        async def close(self) -> None:
            self.close_count += 1

        async def traverse_cell_graph(self, _request: TraverseCellGraphInput) -> CellGraphTraversal:
            started.set()
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

    brain = Brain()

    def open_brain(*, label: str) -> Brain:
        assert label == "cell-edges"
        return brain

    monkeypatch.setattr(cell_edges, "brain_client_from_operator_bearer", open_brain)
    task = asyncio.create_task(cell_edges.traverse_cell_graph(_request()))
    try:
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert brain.close_count >= 1
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_cell_edge_stream_timeout_closes_client_and_is_retryable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Traversal holds one bounded Brain interaction through the streaming RPC completion."""
    from contextunity.forge.lab.core.exceptions import ForgeBrainDependencyTimeoutError

    request = _request()

    class Brain:
        def __init__(self) -> None:
            self.close_count = 0

        async def close(self) -> None:
            self.close_count += 1

        async def traverse_cell_graph(self, _request: TraverseCellGraphInput) -> object:
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

    brain = Brain()

    def open_brain(*, label: str) -> Brain:
        assert label == "cell-edges"
        return brain

    @asynccontextmanager
    async def immediate_timeout(_delay: float):
        raise TimeoutError
        yield

    monkeypatch.setattr(cell_edges, "brain_client_from_operator_bearer", open_brain)
    monkeypatch.setattr(asyncio, "timeout", immediate_timeout)

    with pytest.raises(ForgeBrainDependencyTimeoutError) as raised:
        await cell_edges.traverse_cell_graph(request)

    assert raised.value.code == "FORGE_BRAIN_DEPENDENCY_TIMEOUT"
    assert raised.value.retryable is True
    assert brain.close_count >= 1
