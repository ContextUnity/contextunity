"""Opt-in Docker-network proof for Phase 3 service boundaries."""

from __future__ import annotations

import pytest

from tests.integration_inproc.live_runtime_support import _REAL_LLM_ENABLED, _run_router_auto_extract

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
@pytest.mark.skipif(
    not _REAL_LLM_ENABLED,
    reason="set CU_COMPOSE_E2E=1, CU_CP3_REAL_LLM=1, provider credentials, and catalog config",
)
async def test_live_router_auto_extract_uses_configured_llm() -> None:
    """Prove the production extractor without a test seam or model stub."""
    cell = await _run_router_auto_extract()

    assert cell.get("id")
    assert cell.get("content")
