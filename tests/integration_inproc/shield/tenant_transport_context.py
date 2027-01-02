"""Public Shield gRPC client helpers for in-process integration tests."""

from __future__ import annotations

from collections.abc import Awaitable, Mapping, Sequence
from pathlib import Path

import grpc
import pytest
from contextunity.core import ContextUnit, contextunit_pb2, shield_pb2_grpc
from contextunity.core.sdk.payload import copy_wire_payload, get_str
from contextunity.core.signing import HmacBackend
from contextunity.core.types import ContextUnitPayload
from contextunity.shield.db import ProjectKeyRecord, ProjectPolicy, ShieldDB


class ShieldTransport:
    """Public RPC and external-database setup surface for Shield tests."""

    def __init__(self, address: str, db_path: Path, master_key: str) -> None:
        self.address = address
        self.db_path = db_path
        self.master_key = master_key

    def create_project(
        self,
        project_id: str,
        *,
        hmac_secret: str | None = None,
        permissions: list[str] | None = None,
    ) -> ProjectKeyRecord:
        """Provision test authority data without reaching into the service."""
        return ShieldDB(
            str(self.db_path),
            master_key=self.master_key,
            dev_mode=False,
        ).create_project(project_id, hmac_secret=hmac_secret, permissions=permissions)

    def set_tenant_ceiling(self, project_id: str, tenants: list[str]) -> ProjectPolicy:
        """Seed a tenant ceiling through the platform-operator database path.

        Project admin tokens may only narrow tenants over ``SyncProjectPolicy``;
        widening is the platform operator's direct-database authority, which
        the local ``contextshield project-policy`` CLI also uses.
        """
        return ShieldDB(
            str(self.db_path),
            master_key=self.master_key,
            dev_mode=False,
        ).update_policy(project_id, only_tenants=tenants)

    async def issue_session_token(
        self,
        payload: Mapping[str, object],
        metadata: Sequence[tuple[str, str | bytes]],
    ) -> ContextUnitPayload:
        """Call the public IssueSessionToken RPC over grpc.aio."""
        channel = grpc.aio.insecure_channel(self.address)
        try:
            stub = shield_pb2_grpc.ShieldServiceStub(channel)
            response = await stub.IssueSessionToken(
                ContextUnit(payload=dict(payload)).to_protobuf(contextunit_pb2),
                metadata=metadata,
            )
            return copy_wire_payload(ContextUnit.from_protobuf(response).payload)
        finally:
            await channel.close()

    async def sync_project_policy(
        self,
        payload: Mapping[str, object],
        metadata: Sequence[tuple[str, str | bytes]],
    ) -> ContextUnitPayload:
        """Call the public admin policy RPC over grpc.aio."""
        channel = grpc.aio.insecure_channel(self.address)
        try:
            stub = shield_pb2_grpc.ShieldServiceStub(channel)
            response = await stub.SyncProjectPolicy(
                ContextUnit(payload=dict(payload)).to_protobuf(contextunit_pb2),
                metadata=metadata,
            )
            return copy_wire_payload(ContextUnit.from_protobuf(response).payload)
        finally:
            await channel.close()

    async def put_secret_raw(
        self,
        payload: Mapping[str, object],
        metadata: Sequence[tuple[str, str | bytes]],
    ) -> ContextUnitPayload:
        """Call PutSecret directly for malformed wire-payload coverage."""
        channel = grpc.aio.insecure_channel(self.address)
        try:
            stub = shield_pb2_grpc.ShieldServiceStub(channel)
            response = await stub.PutSecret(
                ContextUnit(payload=dict(payload)).to_protobuf(contextunit_pb2),
                metadata=metadata,
            )
            return copy_wire_payload(ContextUnit.from_protobuf(response).payload)
        finally:
            await channel.close()

    async def rotate_secret_raw(
        self,
        payload: Mapping[str, object],
        metadata: Sequence[tuple[str, str | bytes]],
    ) -> ContextUnitPayload:
        """Call RotateSecret directly for malformed wire-payload coverage."""
        channel = grpc.aio.insecure_channel(self.address)
        try:
            stub = shield_pb2_grpc.ShieldServiceStub(channel)
            response = await stub.RotateSecret(
                ContextUnit(payload=dict(payload)).to_protobuf(contextunit_pb2),
                metadata=metadata,
            )
            return copy_wire_payload(ContextUnit.from_protobuf(response).payload)
        finally:
            await channel.close()

    async def rotate_project_key_raw(
        self,
        payload: Mapping[str, object],
        metadata: Sequence[tuple[str, str | bytes]],
    ) -> ContextUnitPayload:
        """Call RotateProjectKey through the generated public RPC."""
        channel = grpc.aio.insecure_channel(self.address)
        try:
            stub = shield_pb2_grpc.ShieldServiceStub(channel)
            response = await stub.RotateProjectKey(
                ContextUnit(payload=dict(payload)).to_protobuf(contextunit_pb2),
                metadata=metadata,
            )
            return copy_wire_payload(ContextUnit.from_protobuf(response).payload)
        finally:
            await channel.close()

    async def scan_raw(
        self,
        payload: Mapping[str, object],
        metadata: Sequence[tuple[str, str | bytes]] = (),
    ) -> ContextUnitPayload:
        """Call the generated Scan RPC with explicit transport metadata."""
        channel = grpc.aio.insecure_channel(self.address)
        try:
            stub = shield_pb2_grpc.ShieldServiceStub(channel)
            response = await stub.Scan(
                ContextUnit(payload=dict(payload)).to_protobuf(contextunit_pb2),
                metadata=metadata,
            )
            return copy_wire_payload(ContextUnit.from_protobuf(response).payload)
        finally:
            await channel.close()

    async def get_secret_raw(
        self,
        payload: Mapping[str, object],
        metadata: Sequence[tuple[str, str | bytes]] = (),
    ) -> ContextUnitPayload:
        """Call the generated GetSecret RPC with explicit transport metadata."""
        channel = grpc.aio.insecure_channel(self.address)
        try:
            stub = shield_pb2_grpc.ShieldServiceStub(channel)
            response = await stub.GetSecret(
                ContextUnit(payload=dict(payload)).to_protobuf(contextunit_pb2),
                metadata=metadata,
            )
            return copy_wire_payload(ContextUnit.from_protobuf(response).payload)
        finally:
            await channel.close()

    async def public_key(self, project_id: str) -> ContextUnitPayload:
        """Read a project key through the public generated RPC."""
        channel = grpc.aio.insecure_channel(self.address)
        try:
            stub = shield_pb2_grpc.ShieldServiceStub(channel)
            response = await stub.GetProjectPublicKey(
                ContextUnit(payload={"project_id": project_id}).to_protobuf(contextunit_pb2)
            )
            return copy_wire_payload(ContextUnit.from_protobuf(response).payload)
        finally:
            await channel.close()

    def project_policy(self, project_id: str) -> ProjectPolicy | None:
        """Read persisted policy state for a non-mutation assertion."""
        return ShieldDB(
            str(self.db_path),
            master_key=self.master_key,
            dev_mode=False,
        ).get_policy(project_id)


class BearerToken:
    """Token-provider protocol adapter for a Shield-issued bearer."""

    def __init__(self, value: str) -> None:
        self.value = value

    def __call__(self) -> str:
        return self.value


async def issue_bearer(
    transport: ShieldTransport,
    *,
    project_id: str,
    hmac_secret: str,
    permissions: tuple[str, ...],
    tenants: tuple[str, ...],
    agent_id: str | None = None,
) -> str:
    """Exchange a project bootstrap HMAC for a public session bearer."""
    requested: dict[str, object] = {
        "permissions": list(permissions),
        "allowed_tenants": list(tenants),
    }
    if agent_id is not None:
        requested["agent_id"] = agent_id
    response = await transport.issue_session_token(
        {"project_id": project_id, "requested_token": requested},
        HmacBackend(project_id, hmac_secret).get_auth_metadata(),
    )
    bearer = get_str(response, "session_token")
    assert bearer
    return bearer


async def failure_status(call: Awaitable[object]) -> grpc.StatusCode:
    """Return the gRPC status of an RPC that must fail."""
    with pytest.raises(grpc.aio.AioRpcError) as failure:
        _ = await call
    return failure.value.code()


__all__ = ["BearerToken", "ShieldTransport", "failure_status", "issue_bearer"]
