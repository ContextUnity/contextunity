from unittest.mock import AsyncMock

import pytest
from contextunity.core import ContextUnit
from contextunity.core.authz.context import VerifiedAuthContext, reset_auth_context, set_auth_context
from contextunity.core.exceptions import ContextUnityError
from contextunity.core.tokens import ContextToken
from contextunity.shield.secrets.backend import SecretBackend
from contextunity.shield.secrets.models import SecretMeta, SecretValue
from contextunity.shield.service.handlers.secrets import SecretsHandler


@pytest.fixture
def mock_backend():
    return AsyncMock(spec=SecretBackend)


@pytest.fixture
def handler(mock_backend):
    return SecretsHandler(backend=mock_backend)


@pytest.fixture(autouse=True)
def _reset_auth_context():
    reset_auth_context()
    yield
    reset_auth_context()


def _set_token(
    *,
    permissions: tuple[str, ...],
    tenants: tuple[str, ...] = ("tenant-a",),
    agent_id: str | None = None,
    project_id: str = "sample_project",
) -> None:
    token = ContextToken(
        token_id="shield-test",
        user_id="test-user",
        agent_id=agent_id,
        permissions=permissions,
        allowed_tenants=tenants,
    )
    from contextunity.core.tokens import ProjectBound

    set_auth_context(VerifiedAuthContext.from_token(token, "raw-token", project_binding=ProjectBound(project_id)))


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


@pytest.mark.asyncio
async def test_get_secret_requires_exact_path_scope(handler, mock_backend):
    _set_token(permissions=("shield:secrets:read",))
    request = ContextUnit(payload={"path": "tenant-a/api_keys/planner/model_secret_ref", "tenant_id": "tenant-a"})

    with pytest.raises(ContextUnityError, match="missing permission"):
        await handler.get_secret(request)

    mock_backend.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_secret_allows_exact_path_scope(handler, mock_backend):
    path = "tenant-a/api_keys/planner/model_secret_ref"
    _set_token(permissions=("shield:secrets:read", f"shield:secrets:read:{path}"))
    mock_backend.get.return_value = SecretValue(
        path=path,
        value="secret",
        tenant_id="tenant-a",
        tags={"type": "llm_api_key"},
    )
    request = ContextUnit(payload={"path": path, "tenant_id": "tenant-a"})

    response = await handler.get_secret(request)

    payload = ContextUnit.from_protobuf(response).payload
    assert payload["value"] == "secret"
    mock_backend.get.assert_awaited_once_with(path, version=0, tenant_id="tenant-a")


@pytest.mark.asyncio
async def test_get_secret_denies_unlisted_tenant_even_with_path_scope(handler, mock_backend):
    path = "tenant-a/api_keys/planner/model_secret_ref"
    _set_token(
        permissions=("shield:secrets:read", f"shield:secrets:read:{path}"),
        tenants=("tenant-b",),
    )
    request = ContextUnit(payload={"path": path, "tenant_id": "tenant-a"})

    with pytest.raises(ContextUnityError, match="tenant"):
        await handler.get_secret(request)

    mock_backend.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_prompt_requires_project_node_identity(handler, mock_backend):
    path = "sample_project/prompts/planner"
    _set_token(permissions=("shield:secrets:read",), agent_id="node:other:planner")
    request = ContextUnit(payload={"path": path, "tenant_id": "tenant-a"})

    with pytest.raises(ContextUnityError, match="owning project node"):
        await handler.get_secret(request)

    mock_backend.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_prompt_requires_verified_project_owner(handler, mock_backend):
    path = "sample_project/prompts/planner"
    _set_token(
        permissions=("shield:secrets:read",),
        agent_id="node:sample_project:planner",
        project_id="other",
    )
    request = ContextUnit(payload={"path": path, "tenant_id": "tenant-a"})

    with pytest.raises(ContextUnityError, match="caller project"):
        await handler.get_secret(request)

    mock_backend.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_graph_scoped_prompt_requires_verified_project_owner(handler, mock_backend):
    path = "sample_project/prompts/default/planner"
    _set_token(
        permissions=("shield:secrets:read",),
        agent_id="node:sample_project:planner",
        project_id="other",
    )
    request = ContextUnit(payload={"path": path, "tenant_id": "tenant-a"})

    with pytest.raises(ContextUnityError, match="caller project"):
        await handler.get_secret(request)

    mock_backend.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_prompt_allows_project_node_identity_without_prompt_scope(handler, mock_backend):
    path = "sample_project/prompts/planner"
    _set_token(permissions=("shield:secrets:read",), agent_id="node:sample_project:planner")
    mock_backend.get.return_value = SecretValue(
        path=path,
        value="canonical prompt",
        tenant_id="tenant-a",
        tags={"type": "node_prompt"},
    )
    request = ContextUnit(payload={"path": path, "tenant_id": "tenant-a"})

    response = await handler.get_secret(request)

    payload = ContextUnit.from_protobuf(response).payload
    assert payload["value"] == "canonical prompt"
    mock_backend.get.assert_awaited_once_with(path, version=0, tenant_id="tenant-a")


@pytest.mark.asyncio
async def test_put_secret_allows_coarse_write_scope(handler, mock_backend):
    path = "sample_project/prompts/planner"
    _set_token(permissions=("shield:secrets:write",))
    mock_backend.put.return_value = SecretMeta(path=path, tenant_id="tenant-a")
    request = ContextUnit(
        payload={
            "path": path,
            "value": "prompt",
            "tenant_id": "tenant-a",
            "tags": {"type": "node_prompt"},
        }
    )

    response = await handler.put_secret(request)

    payload = ContextUnit.from_protobuf(response).payload
    assert payload["status"] == "ok"
    mock_backend.put.assert_awaited_once()


@pytest.mark.asyncio
async def test_put_prompt_rejects_foreign_project_with_shared_tenant_even_for_admin(handler, mock_backend):
    path = "victim/prompts/default/planner"
    _set_token(
        permissions=("admin:all", "shield:secrets:write"),
        tenants=("shared-tenant",),
        project_id="attacker",
    )
    request = ContextUnit(
        payload={
            "path": path,
            "value": "poisoned prompt",
            "tenant_id": "shared-tenant",
            "tags": {"type": "node_prompt"},
        }
    )

    with pytest.raises(ContextUnityError, match="caller project"):
        await handler.put_secret(request)

    mock_backend.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_put_secret_denies_unlisted_tenant(handler, mock_backend):
    _set_token(permissions=("shield:secrets:write",), tenants=("tenant-b",))
    request = ContextUnit(
        payload={
            "path": "sample_project/prompts/planner",
            "value": "prompt",
            "tenant_id": "tenant-a",
            "tags": {"type": "node_prompt"},
        }
    )

    with pytest.raises(ContextUnityError, match="tenant"):
        await handler.put_secret(request)

    mock_backend.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_secrets_allows_coarse_read_scope(handler, mock_backend):
    _set_token(permissions=("shield:secrets:read",))
    mock_backend.list.return_value = []
    request = ContextUnit(payload={"prefix": "", "tenant_id": "tenant-a"})

    response = await handler.list_secrets(request)

    payload = ContextUnit.from_protobuf(response).payload
    assert payload["secrets"] == []
    mock_backend.list.assert_awaited_once_with("", tenant_id="tenant-a")
