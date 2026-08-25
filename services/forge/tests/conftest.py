"""Shared offline fakes for dashboard route rendering tests."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Forge has no GPU test lane. Prevent pytest-randomly's Thinc reseeder plugin
# from probing Torch/NVML during collection on hosts without a usable GPU driver.
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")


class OfflineBrainAdminClient:
    async def get_analytics_summary(self, **_: object) -> dict:
        return {}

    async def admin_get_memory_layer_stats(self, **_: object) -> dict:
        return {
            "conversation_records": {"count": 0},
            "cells": {"count": 0},
            "embedding_jobs": {},
        }

    async def list_tenants(self) -> list[dict]:
        return []

    async def admin_search_traces(self, **_: object) -> dict:
        return {"traces": [], "total": 0}

    async def get_filter_options(self, **_: object) -> dict:
        return {}

    async def admin_get_trace_details(
        self, _trace_id: str, *, tenant_id: str | None = None
    ) -> None:
        return None

    async def query_conversation_history(self, **_: object) -> list[dict]:
        return []

    async def get_cells(self, **_: object) -> list[dict]:
        return []

    async def get_session_traces(self, _session_id: str, **_: object) -> list[dict]:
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
