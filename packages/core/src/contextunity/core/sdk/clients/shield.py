"""ShieldClient - SDK client for contextunity.shield service."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from contextunity.core.logging import get_contextunit_logger

from ..contextunit import ContextUnit

if TYPE_CHECKING:
    from contextunity.core import ContextToken

logger = get_contextunit_logger(__name__)

contextunit_pb2 = None
shield_pb2_grpc = None


def _ensure_protos():
    global contextunit_pb2, shield_pb2_grpc
    if contextunit_pb2 is None or shield_pb2_grpc is None:
        try:
            from contextunity.core import contextunit_pb2 as cu_pb2
            from contextunity.core import shield_pb2_grpc as shield_grpc

            contextunit_pb2 = cu_pb2
            shield_pb2_grpc = shield_grpc
        except ImportError as exc:
            raise ImportError("Shield gRPC protos not available") from exc


class ShieldClient:
    """Client for interacting with contextunity.shield using ContextUnit protocol."""

    def __init__(
        self,
        host: str | None = None,
        token: "ContextToken | None" = None,
        tenant_id: str | None = None,
    ):
        from contextunity.core.config import get_core_config
        from contextunity.core.discovery import resolve_service_endpoint
        from contextunity.core.grpc_utils import create_channel
        from contextunity.core.sdk.identity import get_tenant_id

        _ensure_protos()
        config = get_core_config()
        t_id = tenant_id or get_tenant_id()
        self.host = host or resolve_service_endpoint(
            "shield",
            configured_host=config.shield_url,
            default_host="localhost:50054",
            tenant_id=t_id,
        )
        self.token = token
        self.channel = create_channel(self.host)
        self._stub = shield_pb2_grpc.ShieldServiceStub(self.channel)

    async def close(self):
        if self.channel:
            await self.channel.close()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()

    def _get_metadata(self) -> list[tuple[str, str]]:
        from contextunity.core import create_grpc_metadata_with_token
        from contextunity.core.signing import get_signing_backend

        actual_token = self.token() if callable(self.token) else self.token
        if isinstance(actual_token, str):
            return [("authorization", f"Bearer {actual_token}")]

        backend = get_signing_backend()
        return create_grpc_metadata_with_token(actual_token, backend=backend)

    async def _call(self, rpc_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        unit = ContextUnit(payload=payload, provenance=[f"sdk:shield_client:{rpc_name.lower()}"])
        req = unit.to_protobuf(contextunit_pb2)
        response_pb = await getattr(self._stub, rpc_name)(req, metadata=self._get_metadata())
        return dict(ContextUnit.from_protobuf(response_pb).payload)

    async def scan(self, *, content: str, categories: list[str] | None = None) -> dict[str, Any]:
        return await self._call("Scan", {"text": content, "validators": categories or []})

    async def get_secret(self, *, path: str, tenant_id: str = "", version: int | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"path": path, "tenant_id": tenant_id}
        if version is not None:
            payload["version"] = version
        return await self._call("GetSecret", payload)

    async def put_secret(
        self,
        *,
        path: str,
        value: str,
        tenant_id: str = "",
        tags: dict[str, Any] | None = None,
        ttl_seconds: int | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "path": path,
            "value": value,
            "tenant_id": tenant_id,
            "tags": tags or {},
        }
        if ttl_seconds is not None:
            payload["ttl_seconds"] = ttl_seconds
        return await self._call("PutSecret", payload)

    async def list_secrets(self, *, prefix: str = "", tenant_id: str = "") -> dict[str, Any]:
        return await self._call("ListSecrets", {"prefix": prefix, "tenant_id": tenant_id})

    async def rotate_secret(
        self,
        *,
        path: str,
        new_value: str,
        tenant_id: str = "",
        invalidate_previous: bool = False,
    ) -> dict[str, Any]:
        return await self._call(
            "RotateSecret",
            {
                "path": path,
                "new_value": new_value,
                "tenant_id": tenant_id,
                "invalidate_previous": invalidate_previous,
            },
        )

    async def encrypt(self, *, data: str, algorithm: str = "aes-256-gcm", key_ref: str = "default") -> dict[str, Any]:
        return await self._call(
            "Encrypt",
            {"plaintext": data, "backend": algorithm, "key_ref": key_ref},
        )

    async def decrypt(self, *, ciphertext_b64: str) -> dict[str, Any]:
        return await self._call("Decrypt", {"ciphertext_b64": ciphertext_b64})

    async def issue_session_token(
        self,
        *,
        project_id: str,
        required_services: dict[str, bool] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"project_id": project_id}
        if required_services:
            payload["required_services"] = required_services
        return await self._call("IssueSessionToken", payload)

    async def get_project_public_key(self, *, project_id: str) -> dict[str, Any]:
        return await self._call("GetProjectPublicKey", {"project_id": project_id})

    async def rotate_project_key(self, *, project_id: str) -> dict[str, Any]:
        return await self._call("RotateProjectKey", {"project_id": project_id})

    async def get_stats(self) -> dict[str, Any]:
        return await self._call("GetStats", {})


__all__ = ["ShieldClient"]
