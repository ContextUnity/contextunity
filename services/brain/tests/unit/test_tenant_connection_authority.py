"""Concrete-tenant and privileged-admin connection authority tests."""

from __future__ import annotations

import pytest

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.tenant_context import require_concrete_tenant_id


@pytest.mark.parametrize(
    "tenant_id",
    ("", " ", " tenant-a", "tenant-a ", "*", "tenant-*", "system", "project", "system:job"),
)
def test_ordinary_storage_rejects_nonconcrete_tenant_identity(tenant_id: str) -> None:
    with pytest.raises(BrainValidationError, match="concrete tenant_id"):
        require_concrete_tenant_id(tenant_id)


@pytest.mark.asyncio
@pytest.mark.asyncio
async def test_ordinary_connection_rejects_wildcard_before_pool_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.storage.postgres import PostgresBrainStore

    store = PostgresBrainStore(dsn="postgresql://unused", schema="brain")

    async def unexpected_pool_access() -> object:
        raise AssertionError("invalid tenant context must not open a pool or execute SQL")

    monkeypatch.setattr(store, "_get_pool", unexpected_pool_access)
    with pytest.raises(BrainValidationError, match="concrete tenant_id"):
        await store.tenant_connection("*")
