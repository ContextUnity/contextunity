from unittest.mock import AsyncMock

import pytest
from contextunity.core import ContextUnit
from contextunity.core.exceptions import ContextUnityError
from contextunity.shield.secrets.backend import SecretBackend
from contextunity.shield.service.handlers.secrets import SecretsHandler


@pytest.fixture
def mock_backend():
    return AsyncMock(spec=SecretBackend)


@pytest.fixture
def handler(mock_backend):
    return SecretsHandler(backend=mock_backend)


@pytest.mark.asyncio
async def test_get_secret_rejects_path_traversal(handler):
    request = ContextUnit(payload={"path": "../secret", "tenant_id": "test_tenant"})
    with pytest.raises(ContextUnityError, match="Invalid path"):
        await handler.get_secret(request)


@pytest.mark.asyncio
async def test_get_secret_rejects_invalid_chars(handler):
    request = ContextUnit(payload={"path": "secr#et", "tenant_id": "test_tenant"})
    with pytest.raises(ContextUnityError, match="Invalid characters in path"):
        await handler.get_secret(request)


@pytest.mark.asyncio
async def test_get_secret_rejects_max_depth(handler):
    request = ContextUnit(payload={"path": "a/b/c/d/e", "tenant_id": "test_tenant"})
    with pytest.raises(ContextUnityError, match="Path depth exceeds maximum"):
        await handler.get_secret(request)


@pytest.mark.asyncio
async def test_put_secret_rejects_non_string_tags(handler):
    request = ContextUnit(
        payload={
            "path": "valid/path",
            "value": "secret",
            "tenant_id": "test_tenant",
            "tags": {"keep": "yes", "drop": 1},
        }
    )

    with pytest.raises(ContextUnityError, match="tags"):
        await handler.put_secret(request)
