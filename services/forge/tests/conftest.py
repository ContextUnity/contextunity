"""Shared offline fakes for dashboard route rendering tests."""

from __future__ import annotations

import os
import sys
from collections.abc import Generator
from pathlib import Path

import pytest

from contextunity.forge.workspace.identity import LocalWorkspace

pytest_plugins = ["support.code_map_parity", "support.workspace_mcp_fixtures"]

_FORGE_RELEASE_PATH = (Path(__file__).parent / "mcp" / "test_code_map_discovery.py").resolve()
_FORGE_RELEASE_TEST = "test_clean_current_checkout_code_map_stays_within_storage_budget"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark canonical MCP test modules without inspecting test source."""
    for item in items:
        path = Path(str(item.path))
        if "mcp" in path.parts:
            item.add_marker(pytest.mark.forge_mcp)
        if item.path.resolve() == _FORGE_RELEASE_PATH and item.name == _FORGE_RELEASE_TEST:
            item.add_marker(pytest.mark.forge_release)


sys.path.insert(0, str(Path(__file__).resolve().parent))

# Forge has no GPU test lane. Prevent pytest-randomly's Thinc reseeder plugin
# from probing Torch/NVML during collection on hosts without a usable GPU driver.
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")


@pytest.fixture(scope="session", autouse=True)
def isolated_forge_mcp_runtime(tmp_path_factory: pytest.TempPathFactory) -> Generator[None]:
    """Keep the real MCP capacity profile out of a shared developer namespace."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(
            "CU_FORGE_MCP_RUNTIME_DIR",
            str(tmp_path_factory.mktemp("forge-mcp-runtime")),
        )
        yield


@pytest.fixture
def public_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[LocalWorkspace, None, None]:
    """Resolve one isolated workspace through Forge's public configuration seam."""
    from support.canonical_git import CanonicalGit
    from support.workspace_mcp_fixtures import configure_workspace_environment

    from contextunity.forge.config import reset_config
    from contextunity.forge.workspace import service as workspace_service

    CanonicalGit.bind(tmp_path, monkeypatch)
    configure_workspace_environment(tmp_path, monkeypatch)
    try:
        yield workspace_service.current_workspace()
    finally:
        reset_config()


class OfflineBrainAdminClient:
    async def get_analytics_summary(self, **_: object) -> dict[str, object]:
        return {}

    async def admin_get_memory_layer_stats(self, **_: object) -> dict[str, object]:
        return {
            "conversation_records": {"count": 0},
            "cells": {"count": 0},
            "embedding_jobs": {},
        }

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
