"""CU-455 Forge status consumes the shared typed Core reader."""

from __future__ import annotations

import json
from uuid import UUID

import pytest
from contextunity.core.service_health import (
    ServiceHealthTarget,
    ServiceHealthView,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health.reader import ServiceHealthReader

from contextunity.forge.cli.status import _status_impl
from contextunity.forge.data import brain_admin_client


class _BrainAdminClient:
    async def __aenter__(self) -> "_BrainAdminClient":
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    async def list_tenants(self) -> list[dict[str, object]]:
        return []

    async def get_analytics_summary(
        self,
        *,
        tenant_id: str | None,
        hours: int,
    ) -> dict[str, object]:
        return {"total_traces": 0, "tenant": tenant_id, "hours": hours}


@pytest.mark.asyncio
async def test_forge_status_json_keeps_liveness_and_degradation_distinct(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    identity = ServiceRuntimeIdentity(
        environment="local",
        service="forge",
        instance="default",
        runtime_id=UUID("00000000-0000-4000-8000-000000000455"),
        target=ServiceHealthTarget(transport="http", health_path="/healthz"),
    )

    async def _read(_self: ServiceHealthReader) -> tuple[ServiceHealthView, ...]:
        return (
            ServiceHealthView(
                identity=identity,
                liveness="serving",
                degradation="unknown",
            ),
        )

    monkeypatch.setattr(brain_admin_client, "BrainAdminClient", _BrainAdminClient)
    monkeypatch.setattr(ServiceHealthReader, "read", _read)
    await _status_impl(tenant=None, hours=24, as_json=True)
    payload = json.loads(capsys.readouterr().out)
    assert payload["service_health"][0]["liveness"] == "serving"
    assert payload["service_health"][0]["degradation"] == "unknown"
