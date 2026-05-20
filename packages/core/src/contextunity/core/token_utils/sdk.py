"""SDK Client Utilities.

Provides a client-side gRPC interceptor to inject security and identity tokens
automatically into outgoing calls.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Optional, Protocol, cast

import grpc

from ..signing import AuthBackend
from ..tokens import ContextToken
from .grpc import create_grpc_metadata_with_token


class _ReplaceableCallDetails(Protocol):
    """Protocol for checking and updating gRPC client call details.

    Used to type-hint the dynamic modification of trailing/call metadata on
    namedtuple-like ClientCallDetails objects.
    """

    metadata: object

    def _replace(self, **kwargs: object) -> object:
        """Create a new ClientCallDetails instance with updated attributes.

        Args:
            **kwargs: Call details fields to override (e.g. metadata).

        Returns:
            A new ClientCallDetails instance with the overrides applied.
        """
        ...


class TokenMetadataInterceptor(grpc.aio.UnaryUnaryClientInterceptor):
    """Client-side gRPC interceptor that automatically attaches identity credentials.

    Injects the authorization token (ContextToken) or signature headers via the
    specified AuthBackend into the call metadata of all outgoing unary-unary RPCs.
    """

    def __init__(self, token: Optional[ContextToken] = None, backend: Optional[AuthBackend] = None):
        """Initialize the token metadata injector.

        Args:
            token: ContextToken containing identity and signature parameters.
            backend: Optional AuthBackend utilized for dynamic signature generation.
        """
        self.token = token
        self.backend = backend

    @staticmethod
    def _normalize_metadata(raw_metadata: object) -> list[tuple[str, str]]:
        """Normalize gRPC metadata structure into a list of string key-value tuples.

        Converts raw metadata iterables to a strict list of 2-tuples of string types.

        Args:
            raw_metadata: Raw iterable of metadata items.

        Returns:
            A list of (key, value) string tuples.
        """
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
        """Intercept outgoing unary-unary calls to inject the security token.

        Modifies the client call details, attaching the authentication headers
        prefixed or resolved by the local ContextToken or AuthBackend.

        Args:
            continuation: The next handler or RPC endpoint runner in the pipeline.
            client_call_details: Object containing destination method, timeout, and metadata.
            request: The outgoing request protobuf message.

        Returns:
            The continuation call result.
        """
        if self.token or self.backend:
            metadata = create_grpc_metadata_with_token(token=self.token, backend=self.backend)
            metadata.extend(self._normalize_metadata(client_call_details.metadata))
            replaceable_call_details = cast(_ReplaceableCallDetails, cast(object, client_call_details))
            updated_call_details = replaceable_call_details._replace(metadata=metadata)
            client_call_details = cast(grpc.aio.ClientCallDetails, updated_call_details)
        return await continuation(client_call_details, request)
