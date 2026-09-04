"""Opt-in Docker-network proof for Phase 3 service boundaries."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from contextunity.core.sdk.payload import get_required_str

if TYPE_CHECKING:
    from integration_inproc.live_runtime_support import _REAL_LLM_ENABLED, _run_router_auto_extract
else:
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

    assert get_required_str(cell, "id", label="auto_extract.cell.id")
    assert get_required_str(cell, "content", label="auto_extract.cell.content")
