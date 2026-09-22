"""Live Router auto-extraction through the public user-turn scheduler."""

from __future__ import annotations

import pytest
from contextunity.core.sdk.payload import get_required_str

from tests.integration.live_runtime_support import REAL_LLM_ENABLED, run_router_auto_extract

pytestmark = [pytest.mark.integration, pytest.mark.integration_live, pytest.mark.slow]


@pytest.mark.asyncio
@pytest.mark.skipif(
    not REAL_LLM_ENABLED,
    reason="set CU_COMPOSE_E2E=1, CU_CP3_REAL_LLM=1, provider credentials, and catalog config",
)
async def test_live_router_auto_extract_uses_configured_llm() -> None:
    """Prove scheduled extraction persists a configured-provider BrainCell."""
    cell = await run_router_auto_extract()

    assert get_required_str(cell, "id", label="auto_extract.cell.id")
    assert get_required_str(cell, "content", label="auto_extract.cell.content")
