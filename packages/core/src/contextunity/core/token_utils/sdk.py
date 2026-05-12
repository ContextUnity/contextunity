"""SDK Client Utilities."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Optional, Protocol, cast

import grpc

from ..signing import AuthBackend
from ..tokens import ContextToken
from .grpc import create_grpc_metadata_with_token


class _ReplaceableCallDetails(Protocol):
    metadata: object

    def _replace(self, **kwargs: object) -> object: ...


class TokenMetadataInterceptor(grpc.aio.UnaryUnaryClientInterceptor):
    """gRPC interceptor to automatically inject token into metadata."""

    def __init__(self, token: Optional[ContextToken] = None, backend: Optional[AuthBackend] = None):
        self.token = token
        self.backend = backend

    @staticmethod
    def _normalize_metadata(raw_metadata: object) -> list[tuple[str, str]]:
        if raw_metadata is None:
            return []
        normalized: list[tuple[str, str]] = []
        candidates: Iterable[object] = cast(Iterable[object], raw_metadata)

        for item in candidates:
            if isinstance(item, tuple) and len(item) == 2:
                key, value = item
                normalized.append((str(key), str(value)))
        return normalized

    async def intercept_unary_unary(self, continuation, client_call_details, request):
        if self.token or self.backend:
            metadata = create_grpc_metadata_with_token(token=self.token, backend=self.backend)
            metadata.extend(self._normalize_metadata(client_call_details.metadata))
            replaceable_call_details = cast(_ReplaceableCallDetails, cast(object, client_call_details))
            updated_call_details = replaceable_call_details._replace(metadata=metadata)
            client_call_details = cast(grpc.aio.ClientCallDetails, updated_call_details)
        return await continuation(client_call_details, request)
