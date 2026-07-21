"""Authorized Router prompt-owner lookup for Execution Trace evidence."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.config import get_core_config
from contextunity.core.grpc_utils import create_channel
from contextunity.core.narrowing import as_json_dict, as_str
from contextunity.core.router_pb2_grpc import RouterServiceStub
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.types import ContextUnitPayload

from contextunity.forge.auth.operator_bearer import resolve_operator_bearer_string

PromptLookupStatus = Literal[
    "resolved",
    "unavailable",
    "unauthorized",
    "version_mismatch",
]


@dataclass(frozen=True, slots=True)
class PromptLookupResult:
    """Fail-closed result of one exact prompt-owner lookup."""

    status: PromptLookupStatus
    prompt_ref: str
    prompt_version: str
    content: str = ""


class PromptOwnerLookup(Protocol):
    """Application port for exact, operator-authorized prompt resolution."""

    async def lookup_system_prompt(
        self,
        *,
        tenant_id: str,
        project_id: str,
        prompt_ref: str,
        prompt_version: str,
    ) -> PromptLookupResult: ...


class RouterPromptOwnerClient:
    """Resolve registered system prompts through Router ownership authority."""

    def __init__(self, host: str | None = None) -> None:
        config = get_core_config()
        self._channel = create_channel(host or config.router_url, config=config)
        self._stub = RouterServiceStub(self._channel)

    @staticmethod
    def _metadata() -> GrpcMetadata | None:
        bearer = resolve_operator_bearer_string()
        if not bearer:
            return None
        return (("authorization", f"Bearer {bearer}"),)

    async def lookup_system_prompt(
        self,
        *,
        tenant_id: str,
        project_id: str,
        prompt_ref: str,
        prompt_version: str,
    ) -> PromptLookupResult:
        """Resolve only the exact requested tenant/project/ref/version tuple."""
        if not all((tenant_id, project_id, prompt_ref, prompt_version)):
            return PromptLookupResult("unavailable", prompt_ref, prompt_version)

        metadata = self._metadata()
        if metadata is None:
            return PromptLookupResult("unauthorized", prompt_ref, prompt_version)

        payload: ContextUnitPayload = {
            "tenant_id": tenant_id,
            "project_id": project_id,
            "prompt_ref": prompt_ref,
            "prompt_version": prompt_version,
        }
        request = ContextUnit(
            payload=payload,
            provenance=["forge:execution_trace:prompt_owner_lookup"],
        ).to_protobuf(contextunit_pb2)
        try:
            response = await self._stub.IntrospectRegistrations(request, metadata=metadata)
        except grpc.RpcError as exc:
            if exc.code() in (grpc.StatusCode.PERMISSION_DENIED, grpc.StatusCode.UNAUTHENTICATED):
                return PromptLookupResult("unauthorized", prompt_ref, prompt_version)
            return PromptLookupResult("unavailable", prompt_ref, prompt_version)

        response_payload = ContextUnit.from_protobuf(response).payload
        lookup = as_json_dict(response_payload.get("prompt_lookup"))
        response_status = as_str(lookup.get("status"))
        response_ref = as_str(lookup.get("prompt_ref"))
        response_version = as_str(lookup.get("prompt_version"))

        if response_status == "unauthorized":
            return PromptLookupResult("unauthorized", prompt_ref, prompt_version)
        if response_status == "version_mismatch":
            return PromptLookupResult("version_mismatch", prompt_ref, prompt_version)
        if response_status != "resolved":
            return PromptLookupResult("unavailable", prompt_ref, prompt_version)
        if response_ref != prompt_ref or response_version != prompt_version:
            return PromptLookupResult("version_mismatch", prompt_ref, prompt_version)

        content = as_str(lookup.get("content"))
        if not content:
            return PromptLookupResult("unavailable", prompt_ref, prompt_version)
        return PromptLookupResult("resolved", prompt_ref, prompt_version, content)

    async def close(self) -> None:
        """Close the Router channel owned by this client."""
        await self._channel.close()


__all__ = [
    "PromptLookupResult",
    "PromptLookupStatus",
    "PromptOwnerLookup",
    "RouterPromptOwnerClient",
]
