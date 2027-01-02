from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path

import grpc
import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.authz.context import VerifiedAuthContext, reset_auth_context, set_auth_context
from contextunity.core.sdk.payload import get_dict_list
from contextunity.core.tokens import ContextToken
from contextunity.shield.config import SecretBackendType, ShieldConfig
from contextunity.shield.helpers import request_payload
from contextunity.shield.service.shield_service import ShieldService, make_response
from cryptography.fernet import Fernet
from tenant_transport_context import AbortContext

ContextUnit = contextunit_pb2.ContextUnit

_TENANT_ID = "tenant-a"
_SECRET_PATH = "service/credentials/access-token"


def _request(payload: Mapping[str, object]) -> ContextUnit:
    return make_response(payload)


@pytest.fixture
def service(tmp_path: Path) -> Iterator[ShieldService]:
    reset_auth_context()
    config = ShieldConfig(dev_mode=True, shield_master_key="", shield_db_path=str(tmp_path / "shield.db"))
    try:
        yield ShieldService(config)
    finally:
        reset_auth_context()


def _set_verified_secret_token(permissions: tuple[str, ...]) -> None:
    token = ContextToken(
        token_id="secret-facade-test",
        permissions=permissions,
        allowed_tenants=(_TENANT_ID,),
    )
    set_auth_context(VerifiedAuthContext.from_token(token, "test-bearer"))


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ("put", "rotate"))
async def test_public_secret_writes_resolve_tenant_before_required_value_validation(
    service: ShieldService, operation: str
) -> None:
    _set_verified_secret_token(("shield:secrets:write",))
    context = AbortContext()
    request = _request({"path": _SECRET_PATH, "tenant_id": "tenant-b"})

    with pytest.raises(grpc.RpcError):
        if operation == "put":
            await service.PutSecret(request, context)
        else:
            await service.RotateSecret(request, context)

    assert context.code() == grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_public_secret_writes_require_permission_before_mutating(service: ShieldService) -> None:
    _set_verified_secret_token(("shield:secrets:write",))
    await service.PutSecret(
        _request({"path": _SECRET_PATH, "value": "original", "tenant_id": _TENANT_ID}),
        AbortContext(),
    )

    _set_verified_secret_token(("shield:secrets:read",))
    denied_put_context = AbortContext()
    with pytest.raises(grpc.RpcError):
        await service.PutSecret(
            _request({"path": _SECRET_PATH, "value": "overwritten", "tenant_id": _TENANT_ID}),
            denied_put_context,
        )
    assert denied_put_context.code() == grpc.StatusCode.PERMISSION_DENIED

    denied_rotate_context = AbortContext()
    with pytest.raises(grpc.RpcError):
        await service.RotateSecret(
            _request({"path": _SECRET_PATH, "new_value": "rotated", "tenant_id": _TENANT_ID}),
            denied_rotate_context,
        )
    assert denied_rotate_context.code() == grpc.StatusCode.PERMISSION_DENIED

    response = await service.GetSecret(
        _request({"path": _SECRET_PATH, "tenant_id": _TENANT_ID}),
        AbortContext(),
    )
    assert request_payload(response)["value"] == "original"


@pytest.mark.asyncio
async def test_public_get_secret_requires_read_permission_before_exposing_seeded_value(service: ShieldService) -> None:
    _set_verified_secret_token(("shield:secrets:write",))
    await service.PutSecret(
        _request({"path": _SECRET_PATH, "value": "original", "tenant_id": _TENANT_ID}),
        AbortContext(),
    )

    denied_context = AbortContext()
    with pytest.raises(grpc.RpcError):
        await service.GetSecret(_request({"path": _SECRET_PATH, "tenant_id": _TENANT_ID}), denied_context)
    assert denied_context.code() == grpc.StatusCode.PERMISSION_DENIED

    _set_verified_secret_token(("shield:secrets:read",))
    response = await service.GetSecret(_request({"path": _SECRET_PATH, "tenant_id": _TENANT_ID}), AbortContext())
    assert request_payload(response)["value"] == "original"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ("../untrusted", "secr#et"))
async def test_public_get_secret_rejects_invalid_paths_through_facade(service: ShieldService, path: str) -> None:
    _set_verified_secret_token(("shield:secrets:read",))
    context = AbortContext()

    with pytest.raises(grpc.RpcError):
        await service.GetSecret(_request({"path": path, "tenant_id": _TENANT_ID}), context)

    assert context.code() == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_public_secret_list_requires_read_permission_before_metadata(service: ShieldService) -> None:
    _set_verified_secret_token(("shield:secrets:write",))
    await service.PutSecret(
        _request({"path": _SECRET_PATH, "value": "original", "tenant_id": _TENANT_ID}),
        AbortContext(),
    )

    _set_verified_secret_token(("shield:secrets:write",))
    denied_list_context = AbortContext()
    with pytest.raises(grpc.RpcError):
        await service.ListSecrets(_request({"prefix": "service", "tenant_id": _TENANT_ID}), denied_list_context)
    assert denied_list_context.code() == grpc.StatusCode.PERMISSION_DENIED

    _set_verified_secret_token(("shield:secrets:read",))
    invalid_prefix_context = AbortContext()
    with pytest.raises(grpc.RpcError):
        await service.ListSecrets(_request({"prefix": "../untrusted", "tenant_id": _TENANT_ID}), invalid_prefix_context)
    assert invalid_prefix_context.code() == grpc.StatusCode.INVALID_ARGUMENT

    response = await service.ListSecrets(_request({"prefix": "service", "tenant_id": _TENANT_ID}), AbortContext())
    secrets = get_dict_list(request_payload(response), "secrets")
    assert len(secrets) == 1
    assert secrets[0]["path"] == _SECRET_PATH


@pytest.mark.asyncio
async def test_public_secret_writes_reject_traversal_before_backend_effect(service: ShieldService) -> None:
    _set_verified_secret_token(("shield:secrets:write",))
    traversal_path = "../untrusted"

    put_context = AbortContext()
    with pytest.raises(grpc.RpcError):
        await service.PutSecret(
            _request({"path": traversal_path, "value": "untrusted", "tenant_id": _TENANT_ID}),
            put_context,
        )
    assert put_context.code() == grpc.StatusCode.INVALID_ARGUMENT

    rotate_context = AbortContext()
    with pytest.raises(grpc.RpcError):
        await service.RotateSecret(
            _request({"path": traversal_path, "new_value": "rotated", "tenant_id": _TENANT_ID}),
            rotate_context,
        )
    assert rotate_context.code() == grpc.StatusCode.INVALID_ARGUMENT

    _set_verified_secret_token(("shield:secrets:read",))
    response = await service.ListSecrets(_request({"prefix": "", "tenant_id": _TENANT_ID}), AbortContext())
    assert request_payload(response)["secrets"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ("service/api_keys/openai", "service/API_KEYS/openai", "service//Api_Keys/openai"))
async def test_public_get_secret_requires_exact_permission_for_api_key_spellings(
    service: ShieldService, path: str
) -> None:
    _set_verified_secret_token(("shield:secrets:read",))
    context = AbortContext()

    with pytest.raises(grpc.RpcError):
        await service.GetSecret(_request({"path": path, "tenant_id": _TENANT_ID}), context)

    assert context.code() == grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_public_get_secret_never_serves_shield_process_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dev env backend is memory-only: GetSecret cannot read SHIELD_MASTER_KEY or other process env."""
    monkeypatch.setenv("SHIELD_MASTER_KEY", Fernet.generate_key().decode())
    config = ShieldConfig(
        dev_mode=True,
        shield_secret_backend=SecretBackendType.ENV,
        shield_db_path=str(tmp_path / "shield.db"),
    )
    env_service = ShieldService(config)
    _set_verified_secret_token(("shield:secrets:read",))
    context = AbortContext()
    try:
        with pytest.raises(grpc.RpcError):
            await env_service.GetSecret(_request({"path": "shield/master/key", "tenant_id": _TENANT_ID}), context)
    finally:
        reset_auth_context()

    assert context.code() is grpc.StatusCode.NOT_FOUND
