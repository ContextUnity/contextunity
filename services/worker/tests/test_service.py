"""Deterministic WorkerService constructor tests."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.worker.service import WorkerService


@pytest.fixture
def service_config(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    cfg = SimpleNamespace(
        worker_engine="temporal",
        temporal_host="localhost:7233",
        brain_endpoint="brain:50051",
    )
    monkeypatch.setattr("contextunity.worker.service.get_config", lambda: cfg)
    return cfg


class TestWorkerServiceInit:
    def test_default_temporal_host(self, service_config: SimpleNamespace) -> None:
        service_config.temporal_host = "localhost:7233"
        defaulted = WorkerService()
        overridden = WorkerService(temporal_host="temporal.prod:7233")
        assert defaulted.temporal_host == "localhost:7233"
        assert overridden.temporal_host == "temporal.prod:7233"
        assert defaulted.engine.__class__.__name__ == "TemporalEngine"
        assert overridden.engine.__class__.__name__ == "TemporalEngine"

    def test_initializes_huey_engine(self, service_config: SimpleNamespace) -> None:
        service_config.worker_engine = "huey"
        service = WorkerService()
        assert service.engine.__class__.__name__ == "HueyEngine"
        assert service.temporal_host is None
