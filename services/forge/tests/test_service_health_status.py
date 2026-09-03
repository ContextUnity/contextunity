"""Forge status consumes the shared typed Core reader."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from contextunity.core.parsing import json_loads
from contextunity.core.service_health import (
    ServiceHealthTarget,
    ServiceHealthView,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health.reader import ServiceHealthReader
from typer.testing import CliRunner

from contextunity.forge.cli.app import app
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


def test_forge_status_json_keeps_liveness_and_degradation_distinct(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed = 0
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

    async def _aclose(_self: ServiceHealthReader) -> None:
        nonlocal closed
        closed += 1

    monkeypatch.setattr(brain_admin_client, "BrainAdminClient", _BrainAdminClient)
    monkeypatch.setattr(ServiceHealthReader, "read", _read)
    monkeypatch.setattr(ServiceHealthReader, "aclose", _aclose)
    result = CliRunner().invoke(app, ["status", "--json"])

    assert result.exit_code == 0, result.stdout
    assert closed == 1
    payload = as_json_dict(json_loads(result.stdout))
    service_health = as_json_dict_list(payload.get("service_health"))
    assert service_health == [
        {
            "identity": {
                "environment": "local",
                "service": "forge",
                "instance": "default",
                "runtime_id": "00000000-0000-4000-8000-000000000455",
                "target": {
                    "transport": "http",
                    "health_service": None,
                    "health_path": "/healthz",
                },
            },
            "liveness": "serving",
            "degradation": "unknown",
            "signals": [],
        }
    ]


def test_forge_status_propagates_service_health_error_after_brain_setup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brain_calls: list[str] = []
    closed = 0
    sentinel = RuntimeError("service health read failed")

    class _FailingBrainAdminClient:
        async def __aenter__(self) -> "_FailingBrainAdminClient":
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        async def list_tenants(self) -> list[dict[str, object]]:
            brain_calls.append("list_tenants")
            return []

        async def get_analytics_summary(
            self,
            *,
            tenant_id: str | None,
            hours: int,
        ) -> dict[str, object]:
            brain_calls.append("get_analytics_summary")
            return {"total_traces": 0, "tenant": tenant_id, "hours": hours}

    async def _read(_self: ServiceHealthReader) -> tuple[ServiceHealthView, ...]:
        raise sentinel

    async def _aclose(_self: ServiceHealthReader) -> None:
        nonlocal closed
        closed += 1

    monkeypatch.setattr(brain_admin_client, "BrainAdminClient", _FailingBrainAdminClient)
    monkeypatch.setattr(ServiceHealthReader, "read", _read)
    monkeypatch.setattr(ServiceHealthReader, "aclose", _aclose)

    with pytest.raises(RuntimeError) as exception:
        CliRunner().invoke(app, ["status", "--json"], catch_exceptions=False)

    assert exception.value is sentinel
    assert brain_calls == ["list_tenants", "get_analytics_summary"]
    assert closed == 1
