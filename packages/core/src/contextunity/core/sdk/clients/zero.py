"""ZeroClient - SDK client for contextunity.zero service."""

from __future__ import annotations

from ._base import BaseServiceClient


class ZeroClient(BaseServiceClient):
    """Client for interacting with contextunity.zero using ContextUnit protocol."""

    _service_name = "zero"
    _default_port = "50055"
    _config_url_attr = "zero_url"
    _stub_class_name = "ZeroServiceStub"

    async def anonymize(
        self,
        *,
        content: str,
        entity_types: list[str] | None = None,
        strategy: str = "mask",
        tenant_id: str = "",
    ) -> dict[str, object]:
        return await self._call(
            "Anonymize",
            {
                "prompt": content,
                "entity_types": entity_types or [],
                "strategy": strategy,
                "tenant_id": tenant_id,
            },
        )

    async def deanonymize(self, *, content: str, session_id: str) -> dict[str, object]:
        return await self._call("Deanonymize", {"text": content, "session_id": session_id})

    async def scan_pii(
        self,
        *,
        content: str,
        sensitivity_threshold: float = 0.8,
        entity_types: list[str] | None = None,
    ) -> dict[str, object]:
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
    ) -> dict[str, object]:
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

    async def destroy_session(self, *, session_id: str) -> dict[str, object]:
        return await self._call("DestroySession", {"session_id": session_id})

    async def get_stats(self) -> dict[str, object]:
        return await self._call("GetStats", {})


__all__ = ["ZeroClient"]
