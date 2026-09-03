"""Owner tests split from the Forge durable job suite."""

from __future__ import annotations

import pytest

from contextunity.forge.jobs.contracts import (
    CODE_MAP_REFRESH_KIND,
    WORKSPACE_PURGE_KIND,
    ClaimedJob,
)
from contextunity.forge.jobs.errors import (
    ForgeJobInvalidArgumentError,
)
from contextunity.forge.jobs.registry import ForgeJobRegistry


def test_registry_is_closed_and_rejects_duplicate_handlers() -> None:
    registry = ForgeJobRegistry()

    async def handler(_claim: ClaimedJob) -> None:
        return None

    with pytest.raises(ForgeJobInvalidArgumentError):
        registry.register("caller.selected.kind", handler)
    registry.register(CODE_MAP_REFRESH_KIND, handler)
    registry.register(WORKSPACE_PURGE_KIND, handler)
    with pytest.raises(ForgeJobInvalidArgumentError):
        registry.register(CODE_MAP_REFRESH_KIND, handler)
