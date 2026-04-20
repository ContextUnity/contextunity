"""ZeroClient - SDK client for contextunity.zero service."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from contextunity.core.logging import get_contextunit_logger

from ..contextunit import ContextUnit

if TYPE_CHECKING:
    from contextunity.core import ContextToken

logger = get_contextunit_logger(__name__)

contextunit_pb2 = None
zero_pb2_grpc = None


def _ensure_protos():
    global contextunit_pb2, zero_pb2_grpc
    if contextunit_pb2 is None or zero_pb2_grpc is None:
        try:
            from contextunity.core import contextunit_pb2 as cu_pb2
            from contextunity.core import zero_pb2_grpc as zero_grpc

            contextunit_pb2 = cu_pb2
            zero_pb2_grpc = zero_grpc
        except ImportError as exc:
            raise ImportError("Zero gRPC protos not available") from exc


class ZeroClient:
    """Client for interacting with contextunity.zero using ContextUnit protocol."""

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
            "zero",
            configured_host=config.zero_url,
            default_host="localhost:50055",
            tenant_id=t_id,
        )
        self.token = token
        self.channel = create_channel(self.host)
        self._stub = zero_pb2_grpc.ZeroServiceStub(self.channel)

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
        unit = ContextUnit(payload=payload, provenance=[f"sdk:zero_client:{rpc_name.lower()}"])
        req = unit.to_protobuf(contextunit_pb2)
        response_pb = await getattr(self._stub, rpc_name)(req, metadata=self._get_metadata())
        return dict(ContextUnit.from_protobuf(response_pb).payload)

    async def anonymize(
        self,
        *,
        content: str,
        entity_types: list[str] | None = None,
        strategy: str = "mask",
        tenant_id: str = "",
    ) -> dict[str, Any]:
        return await self._call(
            "Anonymize",
            {
                "prompt": content,
                "entity_types": entity_types or [],
                "strategy": strategy,
                "tenant_id": tenant_id,
            },
        )

    async def deanonymize(self, *, content: str, session_id: str) -> dict[str, Any]:
        return await self._call("Deanonymize", {"text": content, "session_id": session_id})

    async def scan_pii(
        self,
        *,
        content: str,
        sensitivity_threshold: float = 0.8,
        entity_types: list[str] | None = None,
    ) -> dict[str, Any]:
        return await self._call(
            "ScanPII",
            {
                "text": content,
                "sensitivity_threshold": sensitivity_threshold,
                "entity_types": entity_types or [],
            },
        )

    async def process_prompt(
        self,
        *,
        prompt: str,
        mode: str = "anonymize",
        preserve_format: bool = True,
        session_id: str = "",
        tenant_id: str = "",
    ) -> dict[str, Any]:
        return await self._call(
            "ProcessPrompt",
            {
                "prompt": prompt,
                "mode": mode,
                "preserve_format": preserve_format,
                "session_id": session_id,
                "tenant_id": tenant_id,
            },
        )

    async def destroy_session(self, *, session_id: str) -> dict[str, Any]:
        return await self._call("DestroySession", {"session_id": session_id})

    async def get_stats(self) -> dict[str, Any]:
        return await self._call("GetStats", {})


__all__ = ["ZeroClient"]
