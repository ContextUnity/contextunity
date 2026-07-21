"""CU-455 Forge HTTP runtime registration lifecycle."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest
from contextunity.core.service_health.runtime import (
    get_service_runtime_handle,
    reset_service_runtime_registry,
)

from contextunity.forge import app as app_module
from contextunity.forge.config import ForgeConfig


@pytest.mark.asyncio
async def test_forge_lifespan_registers_closed_healthz_target_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_service_runtime_registry()
    config = ForgeConfig.model_validate(
        {
            "local_mode": True,
            "host": "127.0.0.1",
            "http_port": 8300,
            "redis": {"enabled": True, "url": "redis://localhost:6379"},
        }
    )

    async def _heartbeat() -> None:
        await asyncio.Event().wait()

    heartbeat = asyncio.create_task(_heartbeat())
    register = AsyncMock(return_value=heartbeat)
    monkeypatch.setattr(app_module, "get_config", lambda: config)
    monkeypatch.setattr(app_module, "register_service", register)

    async with app_module.lifespan(app_module.app):
        handle = get_service_runtime_handle("forge")
        assert handle is not None
        assert handle.identity.target.transport == "http"
        assert handle.identity.target.health_path == "/healthz"
        assert register.await_args.kwargs["identity"] == handle.identity

    assert heartbeat.cancelled()
    assert get_service_runtime_handle("forge") is None
