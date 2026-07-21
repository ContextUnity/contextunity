"""CU-455 platform status renders liveness and degradation separately."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import UUID

from contextunity.cli.main import app
from contextunity.core.service_health import (
    ServiceDegradationCode,
    ServiceDegradationSignal,
    ServiceHealthTarget,
    ServiceHealthView,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health.reader import ServiceHealthReader
from typer.testing import CliRunner


def test_status_json_preserves_separate_liveness_and_degradation(monkeypatch) -> None:
    now = datetime(2026, 7, 20, 16, 0, tzinfo=UTC)
    identity = ServiceRuntimeIdentity(
        environment="local",
        service="worker",
        instance="default",
        runtime_id=UUID("00000000-0000-4000-8000-000000000455"),
        target=ServiceHealthTarget(
            transport="grpc",
            health_service="contextunity.worker.WorkerService",
        ),
    )
    view = ServiceHealthView(
        identity=identity,
        liveness="serving",
        degradation="active",
        signals=(
            ServiceDegradationSignal(
                component="brain_embedding",
                code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
                severity="critical",
                first_observed_at=now,
                last_observed_at=now,
                count=2,
            ),
        ),
    )

    closed: list[ServiceHealthReader] = []

    async def _read(_self: ServiceHealthReader):
        return (view,)

    async def _aclose(reader: ServiceHealthReader) -> None:
        closed.append(reader)

    monkeypatch.setattr(ServiceHealthReader, "read", _read)
    monkeypatch.setattr(ServiceHealthReader, "aclose", _aclose)
    result = CliRunner().invoke(app, ["status", "--json"])
    assert result.exit_code == 0
    assert len(closed) == 1
    payload = json.loads(result.stdout)
    assert payload[0]["liveness"] == "serving"
    assert payload[0]["degradation"] == "active"
    assert payload[0]["signals"][0]["count"] == 2
