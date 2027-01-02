"""In-process Shield public RPCs: real SDK → interceptor → servicer → firewall and secret store."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import uuid4

import grpc
import pytest
from contextunity.core import ShieldClient, contextunit_pb2, shield_pb2_grpc
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk import ContextUnit as SdkContextUnit
from contextunity.core.sdk.payload import get_bool, get_dict_list, get_float, get_str
from contextunity.core.signing import HmacBackend
from contextunity.core.types import ContextUnitPayload

from tests.integration_inproc.loopback import open_channel
from tests.integration_inproc.shield.session_support import mint_session
from tests.integration_inproc.shield.tenant_transport_context import BearerToken

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


def _assert_scan_allowed(result: ContextUnitPayload) -> None:
    assert get_bool(result, "allowed") is True
    assert get_bool(result, "blocked") is False
    assert get_str(result, "severity") == "LOW"
    assert get_dict_list(result, "threats") == []
    assert get_float(result, "latency_ms") >= 0.0


def _persisted_secret(db_path: Path, path: str, tenant_id: str) -> tuple[list[tuple[object, ...]], tuple[object, ...]]:
    """Read the raw stored rows for one secret path, bypassing Shield."""
    connection = sqlite3.connect(db_path)
    try:
        persisted_rows = connection.execute(
            "SELECT * FROM secrets WHERE path = ? AND tenant_id = ?",
            (path, tenant_id),
        ).fetchall()
        row = connection.execute(
            "SELECT value_encrypted, encryption_backend FROM secrets WHERE path = ? AND tenant_id = ?",
            (path, tenant_id),
        ).fetchone()
    finally:
        connection.close()
    return persisted_rows, row


@pytest.mark.asyncio
async def test_scan_roundtrip_allowed(shield_grpc_addr: str) -> None:
    """Session-minted token with shield:check scans benign content through grpc.aio."""
    bearer = await mint_session(shield_grpc_addr, permissions=(Permissions.SHIELD_CHECK,))
    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(bearer)) as client:
        result = await client.scan(content="hello from inproc tests", categories=[])
    _assert_scan_allowed(result)


@pytest.mark.asyncio
async def test_scan_permission_denied(shield_grpc_addr: str) -> None:
    """Scan RPC requires shield:check; wrong scope fails closed at the interceptor."""
    bearer = await mint_session(shield_grpc_addr, permissions=(Permissions.BRAIN_READ,))
    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(bearer)) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.scan(content="x", categories=[])
    assert "PERMISSION_DENIED" in str(exc.value)
    assert get_str(exc.value.details, "upstream_service") == "Shield"
    assert get_str(exc.value.details, "upstream_rpc") == "Scan"


@pytest.mark.asyncio
async def test_secret_roundtrip_allowed_with_signed_session(
    shield_grpc_addr: str,
    tmp_path: Path,
) -> None:
    """An allowed public Put/Get round-trip never persists its plaintext sentinel."""
    path = "inproc/session-secret"
    value = f"sqlite-at-rest-sentinel-{uuid4()}"
    bearer = await mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ, Permissions.SHIELD_SECRETS_WRITE),
    )

    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(bearer)) as client:
        stored = await client.put_secret(path=path, value=value, tags={"owner": "inproc"})
        retrieved = await client.get_secret(path=path)

    persisted_rows, row = _persisted_secret(tmp_path / "shield-inproc.db", path, "test-project")

    assert row is not None
    assert len(persisted_rows) == 1
    serialized_rows = ["\n".join(str(field) for field in persisted_row) for persisted_row in persisted_rows]
    assert all(value not in serialized_row for serialized_row in serialized_rows)
    encrypted_value, encryption_backend = row
    assert isinstance(encrypted_value, str)
    assert isinstance(encryption_backend, str)
    assert encrypted_value != value
    assert encryption_backend == "fernet"
    assert get_str(stored, "path") == path
    assert get_str(stored, "status") == "ok"
    assert get_str(retrieved, "path") == path
    assert get_str(retrieved, "value") == value
    assert get_str(retrieved, "tenant_id") == "test-project"


@pytest.mark.asyncio
async def test_secret_put_overwrites_latest_value_for_allowed_tenant(shield_grpc_addr: str) -> None:
    """A permitted tenant can overwrite one path and read back the latest value through grpc.aio."""
    path = "inproc/overwrite-secret"
    tenant_id = "test-project"
    bearer = await mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ, Permissions.SHIELD_SECRETS_WRITE),
    )

    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(bearer)) as client:
        first = await client.put_secret(path=path, value="initial", tenant_id=tenant_id)
        latest = await client.put_secret(path=path, value="latest", tenant_id=tenant_id)
        retrieved = await client.get_secret(path=path, tenant_id=tenant_id)

    assert get_str(first, "status") == "ok"
    assert get_str(latest, "status") == "ok"
    assert get_str(retrieved, "path") == path
    assert get_str(retrieved, "tenant_id") == tenant_id
    assert get_str(retrieved, "value") == "latest"


@pytest.mark.asyncio
async def test_secret_get_without_read_permission_discloses_no_plaintext(
    shield_grpc_addr: str,
) -> None:
    """A valid signed session without read scope cannot receive a seeded secret value."""
    path = "inproc/read-forbidden-secret"
    value = "must-not-leak-from-get-secret"
    allowed_bearer = await mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ, Permissions.SHIELD_SECRETS_WRITE),
    )
    denied_bearer = await mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_WRITE,),
    )

    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(allowed_bearer)) as client:
        await client.put_secret(path=path, value=value)

    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(denied_bearer)) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.get_secret(path=path)

    assert "PERMISSION_DENIED" in str(exc.value)
    assert value not in str(exc.value)
    assert value not in str(exc.value.details)
    assert not get_str(exc.value.details, "value")


@pytest.mark.asyncio
async def test_secret_put_without_write_permission_does_not_disclose_or_persist(
    shield_grpc_addr: str,
    tmp_path: Path,
) -> None:
    """Removing write scope aborts public PutSecret without exposing or storing its value."""
    path = "inproc/forbidden-secret"
    value = "must-not-persist-or-leak"
    bearer = await mint_session(shield_grpc_addr, permissions=(Permissions.SHIELD_SECRETS_READ,))

    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(bearer)) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.put_secret(path=path, value=value)
        with pytest.raises(PlatformServiceError) as missing:
            await client.get_secret(path=path)

    assert "PERMISSION_DENIED" in str(exc.value)
    assert value not in str(exc.value)
    assert value not in str(exc.value.details)
    assert "(NOT_FOUND)" in str(missing.value)
    assert value not in str(missing.value)
    assert value not in str(missing.value.details)
    assert _persisted_secret(tmp_path / "shield-inproc.db", path, "test-project")[0] == []


@pytest.mark.asyncio
async def test_secret_put_rejects_altered_tenant_binding(shield_grpc_addr: str) -> None:
    """A signed secret session cannot move its write to a tenant outside its binding."""
    value = "tenant-bound-secret"
    bearer = await mint_session(shield_grpc_addr, permissions=(Permissions.SHIELD_SECRETS_WRITE,))

    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(bearer)) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.put_secret(
                path="inproc/altered-tenant-secret",
                value=value,
                tenant_id="other-tenant",
            )

    assert "PERMISSION_DENIED" in str(exc.value)
    assert value not in str(exc.value)
    assert value not in str(exc.value.details)


@pytest.mark.asyncio
async def test_issue_session_token_accepts_public_bootstrap_hmac(shield_grpc_addr: str) -> None:
    """IssueSessionToken publicly accepts the project HMAC and returns a session bearer."""
    request = SdkContextUnit(payload={"project_id": "test-project"}).to_protobuf(contextunit_pb2)
    async with open_channel(shield_grpc_addr) as channel:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        response = await stub.IssueSessionToken(
            request,
            metadata=HmacBackend("test-project", "test-secret-1234").get_auth_metadata(),
        )

    payload = SdkContextUnit.from_protobuf(response).payload
    assert get_str(payload, "session_token")
    assert get_str(payload, "kid")
    assert get_float(payload, "expires_at") > 0.0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("project_id", "bootstrap_secret"),
    [
        pytest.param("test-project", "wrong-bootstrap-secret", id="incorrect-proof"),
        pytest.param("other-project", "test-secret-1234", id="altered-project-binding"),
        pytest.param("test-project", None, id="malformed-proof"),
    ],
)
async def test_issue_session_token_fails_closed_for_invalid_bootstrap_proof(
    shield_grpc_addr: str,
    project_id: str,
    bootstrap_secret: str | None,
) -> None:
    """Malformed, incorrect, or wrong-project bootstrap proofs never mint a session token."""
    request = SdkContextUnit(payload={"project_id": project_id}).to_protobuf(contextunit_pb2)
    metadata = (
        HmacBackend("test-project", bootstrap_secret).get_auth_metadata()
        if bootstrap_secret is not None
        else (("authorization", "Bearer malformed-bootstrap-proof"),)
    )
    async with open_channel(shield_grpc_addr) as channel:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        with pytest.raises(grpc.aio.AioRpcError) as rejected:
            await stub.IssueSessionToken(request, metadata=metadata)

    assert rejected.value.code() is grpc.StatusCode.UNAUTHENTICATED
    assert "session_token" not in str(rejected.value)
