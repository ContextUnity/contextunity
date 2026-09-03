"""Worker embedding capability degradation adapter."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from contextunity.core.service_health import ServiceDegradationCode, ServiceDegradationTransition
from contextunity.core.types import JsonDict
from contextunity.worker.jobs import memory_synthesis_preflight as preflight_module
from contextunity.worker.jobs.memory_synthesis_preflight import (
    embedding_capability_degradation_transition,
    embedding_preflight_result,
)

from .memory_synthesis_helpers import FakeBrain


class _UnusedDlq:
    async def write(self, event: JsonDict) -> None:
        _ = event
        raise AssertionError("ready capability must not write the DLQ")

    async def replay(self) -> AsyncIterator[JsonDict]:
        if False:
            yield {}


class _QueuedOnlyPublisher:
    def __init__(self) -> None:
        self.transitions: list[ServiceDegradationTransition] = []

    def submit(self, transition: ServiceDegradationTransition) -> bool:
        self.transitions.append(transition)
        return True


@pytest.mark.asyncio
async def test_embedding_preflight_queues_optional_projection_without_awaiting_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publisher = _QueuedOnlyPublisher()

    def _publisher(_service: str) -> _QueuedOnlyPublisher:
        return publisher

    monkeypatch.setattr(preflight_module, "try_get_service_degradation_publisher", _publisher)
    result = await embedding_preflight_result(
        client=FakeBrain([]),
        writer=_UnusedDlq(),
        tenant_id="tenant-a",
        run_id="run-a",
    )
    assert result is None
    assert len(publisher.transitions) == 1
    assert publisher.transitions[0].state == "recovered"


def test_embedding_capability_degradation_mapping_is_closed() -> None:
    active = embedding_capability_degradation_transition(
        {"enabled": True, "vector_backend_available": False, "status": "unavailable"}
    )
    ready = embedding_capability_degradation_transition(
        {"enabled": True, "vector_backend_available": True, "status": "ready"}
    )
    disabled = embedding_capability_degradation_transition(
        {"enabled": False, "vector_backend_available": False, "status": "unavailable"}
    )
    assert active is not None
    assert active.code is ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE
    assert active.state == "active"
    assert ready is not None and ready.state == "recovered"
    assert disabled is not None and disabled.state == "recovered"
    assert embedding_capability_degradation_transition({"status": "unavailable"}) is None
    assert (
        embedding_capability_degradation_transition({"enabled": True, "status": "unavailable", "error": "raw"}) is None
    )
