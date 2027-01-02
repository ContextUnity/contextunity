"""Forge dashboard test collection setup."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from contextunity.core.config.models import RedisConfig
from fakeredis import FakeServer
from fakeredis.aioredis import FakeRedis

_SUPPORT_ROOT = str(Path(__file__).parent)
if _SUPPORT_ROOT not in sys.path:
    sys.path.insert(0, _SUPPORT_ROOT)
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")


class OfflineBrainAdminClient:
    async def get_analytics_summary(self, **_: object) -> dict[str, object]:
        return {}

    async def admin_get_memory_layer_stats(self, **_: object) -> dict[str, object]:
        return {"conversation_records": {"count": 0}, "cells": {"count": 0}, "embedding_jobs": {}}

    async def list_tenants(self) -> list[dict[str, object]]:
        return []

    async def admin_search_traces(self, **_: object) -> dict[str, object]:
        return {"traces": [], "total": 0}

    async def get_filter_options(self, **_: object) -> dict[str, object]:
        return {}

    async def admin_get_trace_details(
        self, _trace_id: str, *, tenant_id: str | None = None
    ) -> None:
        return None

    async def query_conversation_history(self, **_: object) -> list[dict[str, object]]:
        return []

    async def get_cells(self, **_: object) -> list[dict[str, object]]:
        return []

    async def get_session_traces(self, _session_id: str, **_: object) -> list[dict[str, object]]:
        return []

    async def close(self) -> None:
        return None

    async def __aenter__(self) -> "OfflineBrainAdminClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()


@pytest.fixture
def offline_dashboard_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "contextunity.forge.data.brain_admin_client.BrainAdminClient",
        OfflineBrainAdminClient,
    )


@pytest.fixture(autouse=True)
def forge_revocation_redis(monkeypatch: pytest.MonkeyPatch) -> FakeServer:
    """Serve the default Redis URL from memory; every other URL stays unreachable."""
    server = FakeServer()

    def from_url(url: str, **_options: object) -> FakeRedis:
        if url != RedisConfig().url:
            raise ConnectionError(f"Redis is offline in Forge tests: {url}")
        return FakeRedis(server=server, decode_responses=True)

    monkeypatch.setattr("redis.asyncio.from_url", from_url)
    return server
