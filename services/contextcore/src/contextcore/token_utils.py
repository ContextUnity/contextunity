"""Centralized token handling utilities for ContextUnity services.

This module provides unified token extraction and forwarding for:
- gRPC services (metadata)
- HTTP services (headers)
- SDK clients (metadata injection)

All services should use these utilities for consistent token handling.
"""

from __future__ import annotations

import logging
from typing import Optional

import grpc

from .tokens import ContextToken

logger = logging.getLogger(__name__)

# gRPC metadata keys
GRPC_AUTH_HEADER = "authorization"
GRPC_TOKEN_HEADER = "x-context-token"  # nosec B105

# HTTP header keys
HTTP_AUTH_HEADER = "HTTP_AUTHORIZATION"
HTTP_TOKEN_HEADER = "X-Context-Token"  # nosec B105


# =========================================
# gRPC Token Utilities
# =========================================


def extract_token_from_grpc_metadata(
    context: grpc.ServicerContext,
) -> Optional[ContextToken]:
    """Extract ContextToken from gRPC invocation metadata.

    Parses serialized token (JSON base64) to restore full ContextToken with permissions.

    Looks for token in:
    1. metadata['authorization'] (Bearer token)
    2. metadata['x-context-token'] (direct token)

    Args:
        context: gRPC servicer context with invocation_metadata()

    Returns:
        ContextToken if found, None otherwise

    Example:
        async def MyMethod(self, request, context):
            token = extract_token_from_grpc_metadata(context)
            if not token:
                context.abort(grpc.StatusCode.UNAUTHENTICATED, "Missing token")
    """
    try:
        metadata = dict(context.invocation_metadata())

        # Check Authorization header (Bearer token)
        auth_header = metadata.get(GRPC_AUTH_HEADER, "")
        if auth_header.startswith("Bearer "):
            token_str = auth_header[7:].strip()
            if token_str:
                # Parse serialized token (JSON base64) to restore full ContextToken
                return parse_token_string(token_str)

        # Check x-context-token header (direct token)
        token_str = metadata.get(GRPC_TOKEN_HEADER, "").strip()
        if token_str:
            # Parse serialized token (JSON base64) to restore full ContextToken
            return parse_token_string(token_str)

    except Exception as e:
        logger.warning(f"Failed to extract token from gRPC metadata: {e}")

    return None


def create_grpc_metadata_with_token(
    token: Optional[ContextToken],
    additional_metadata: Optional[list[tuple[str, str]]] = None,
) -> list[tuple[str, str]]:
    """Create gRPC metadata list with ContextToken.

    Serializes full ContextToken (with permissions) for transmission.

    Args:
        token: ContextToken to include (None = no token)
        additional_metadata: Optional additional metadata tuples

    Returns:
        List of (key, value) tuples for gRPC metadata

    Example:
        token = ContextToken(token_id="abc", permissions=("read", "write"))
        metadata = create_grpc_metadata_with_token(token)
        response = await stub.Method(request, metadata=metadata)
    """
    metadata = []

    if token:
        # Serialize full token (with permissions) for transmission
        token_str = serialize_token(token)
        # Add token as Bearer token in authorization header
        metadata.append((GRPC_AUTH_HEADER, f"Bearer {token_str}"))
        # Also add as x-context-token for compatibility
        metadata.append((GRPC_TOKEN_HEADER, token_str))

    if additional_metadata:
        metadata.extend(additional_metadata)

    return metadata


# =========================================
# HTTP Token Utilities
# =========================================


def extract_token_from_http_request(request) -> Optional[ContextToken]:
    """Extract ContextToken from HTTP request (Django/FastAPI).

    Looks for token in:
    1. request.META['HTTP_AUTHORIZATION'] (Bearer token)
    2. request.META['HTTP_X_CONTEXT_TOKEN'] (direct token)
    3. request.headers.get('Authorization') (FastAPI)
    4. request.headers.get('X-Context-Token') (FastAPI)
    5. request.session.get('context_token') (Django session)
    6. request.context_token (if set by middleware)

    Args:
        request: Django HttpRequest or FastAPI Request object

    Returns:
        ContextToken if found, None otherwise

    Example:
        def my_view(request):
            token = extract_token_from_http_request(request)
            if not token:
                return HttpResponse("Unauthorized", status=401)
    """
    try:
        # Try Django-style META
        if hasattr(request, "META"):
            # Check Authorization header
            auth_header = request.META.get(HTTP_AUTH_HEADER, "")
            if auth_header.startswith("Bearer "):
                token_str = auth_header[7:].strip()
                if token_str:
                    return ContextToken(token_id=token_str, permissions=())

            # Check X-Context-Token header
            token_str = request.META.get(
                f"HTTP_{HTTP_TOKEN_HEADER.upper().replace('-', '_')}", ""
            )
            if token_str:
                return ContextToken(token_id=token_str, permissions=())

        # Try FastAPI-style headers
        if hasattr(request, "headers"):
            auth_header = request.headers.get("authorization", "")
            if auth_header.startswith("Bearer "):
                token_str = auth_header[7:].strip()
                if token_str:
                    return ContextToken(token_id=token_str, permissions=())

            token_str = request.headers.get(HTTP_TOKEN_HEADER.lower(), "")
            if token_str:
                return ContextToken(token_id=token_str, permissions=())

        # Check Django session
        if hasattr(request, "session"):
            token_data = request.session.get("context_token")
            if token_data:
                if isinstance(token_data, dict):
                    return ContextToken(
                        token_id=token_data.get("token_id", ""),
                        permissions=tuple(token_data.get("permissions", [])),
                        exp_unix=token_data.get("exp_unix"),
                    )
                elif isinstance(token_data, ContextToken):
                    return token_data

        # Check request attribute (set by middleware)
        if hasattr(request, "context_token"):
            token = request.context_token
            if isinstance(token, ContextToken):
                return token

    except Exception as e:
        logger.warning(f"Failed to extract token from HTTP request: {e}")

    return None


def create_http_headers_with_token(
    token: Optional[ContextToken],
    additional_headers: Optional[dict[str, str]] = None,
) -> dict[str, str]:
    """Create HTTP headers dict with ContextToken.

    Args:
        token: ContextToken to include (None = no token)
        additional_headers: Optional additional headers

    Returns:
        Dict of headers for HTTP requests

    Example:
        headers = create_http_headers_with_token(token)
        response = requests.get(url, headers=headers)
    """
    headers = {}

    if token:
        headers["Authorization"] = f"Bearer {token.token_id}"
        headers[HTTP_TOKEN_HEADER] = token.token_id

    if additional_headers:
        headers.update(additional_headers)

    return headers


# =========================================
# SDK Client Utilities
# =========================================


class TokenMetadataInterceptor(grpc.aio.UnaryUnaryClientInterceptor):
    """gRPC interceptor to automatically inject token into metadata.

    Usage:
        channel = grpc.aio.insecure_channel("localhost:50051")
        interceptor = TokenMetadataInterceptor(token)
        intercepted_channel = grpc.aio.intercept_channel(channel, interceptor)
        stub = ServiceStub(intercepted_channel)
    """

    def __init__(self, token: Optional[ContextToken]):
        self.token = token

    async def intercept_unary_unary(self, continuation, client_call_details, request):
        """Intercept unary-unary calls to add token metadata."""
        if self.token:
            metadata = create_grpc_metadata_with_token(self.token)
            if client_call_details.metadata:
                metadata.extend(client_call_details.metadata)
            client_call_details = client_call_details._replace(metadata=metadata)
        return await continuation(client_call_details, request)


# =========================================
# Token Parsing (Future: JWT/Biscuit)
# =========================================


def serialize_token(token: ContextToken, *, secret_key: str | None = None) -> str:
    """Serialize ContextToken to string for network transmission.

    Uses JSON base64 encoding with optional HMAC-SHA256 signature.
    When secret_key is provided, the output format is: `payload.signature`
    where signature = HMAC-SHA256(payload, secret_key).

    If secret_key is not provided, falls back to reading CONTEXTUNITY_SECRET_KEY
    from environment. If neither available, serializes without signature.

    Args:
        token: ContextToken to serialize
        secret_key: HMAC signing key (falls back to CONTEXTUNITY_SECRET_KEY env)

    Returns:
        Signed or unsigned serialized token string
    """
    import base64
    import hashlib
    import hmac
    import json
    import os

    data = {
        "token_id": token.token_id,
        "permissions": list(token.permissions),
    }
    if token.allowed_tenants:
        data["allowed_tenants"] = list(token.allowed_tenants)
    if token.exp_unix is not None:
        data["exp_unix"] = token.exp_unix

    json_str = json.dumps(data, sort_keys=True)
    payload = base64.b64encode(json_str.encode()).decode()

    # Sign with HMAC if secret is available
    key = secret_key or os.getenv("CONTEXTUNITY_SECRET_KEY", "")
    if key:
        sig = hmac.new(key.encode(), payload.encode(), hashlib.sha256).hexdigest()
        return f"{payload}.{sig}"

    return payload


def parse_token_string(
    token_str: str, *, secret_key: str | None = None
) -> Optional[ContextToken]:
    """Parse serialized token string back to ContextToken.

    Supports:
    - Signed format: `payload.signature` (HMAC-SHA256 verified)
    - Unsigned JSON base64 (legacy) — allowed_tenants will be empty
    - Plain token_id (legacy fallback) — no permissions, no tenants

    When secret_key is provided (or CONTEXTUNITY_SECRET_KEY is set),
    HMAC signature is verified. Unsigned tokens are accepted but
    get empty allowed_tenants (most restrictive for project tokens).

    Args:
        token_str: Serialized token string
        secret_key: HMAC verification key (falls back to CONTEXTUNITY_SECRET_KEY env)

    Returns:
        ContextToken if valid, None otherwise
    """
    import base64
    import hashlib
    import hmac
    import json
    import os

    if not token_str or not token_str.strip():
        return None

    token_str = token_str.strip()

    # Remove "Bearer " prefix if present
    if token_str.startswith("Bearer "):
        token_str = token_str[7:].strip()

    key = secret_key or os.getenv("CONTEXTUNITY_SECRET_KEY", "")

    # Try signed format: payload.hmac_hex
    # HMAC-SHA256 hex digest is always exactly 64 hex chars
    if "." in token_str:
        parts = token_str.rsplit(".", 1)
        if len(parts) == 2:
            payload, sig = parts
            # Check if sig looks like a hex HMAC (64 hex chars)
            is_hmac_sig = len(sig) == 64 and all(c in "0123456789abcdef" for c in sig)
            if is_hmac_sig:
                if key:
                    expected_sig = hmac.new(
                        key.encode(), payload.encode(), hashlib.sha256
                    ).hexdigest()
                    if not hmac.compare_digest(sig, expected_sig):
                        logger.warning("Token HMAC signature verification failed")
                        return None
                # Signature valid (or no key to verify) — parse payload
                try:
                    decoded = base64.b64decode(payload)
                    data = json.loads(decoded)
                    return ContextToken(
                        token_id=data["token_id"],
                        permissions=tuple(data.get("permissions", [])),
                        allowed_tenants=tuple(data.get("allowed_tenants", [])),
                        exp_unix=data.get("exp_unix"),
                    )
                except (base64.binascii.Error, json.JSONDecodeError, KeyError, UnicodeDecodeError):
                    pass

    # Try unsigned JSON base64 format (legacy — no allowed_tenants)
    try:
        decoded = base64.b64decode(token_str)
        data = json.loads(decoded)
        if key:
            logger.warning(
                "Unsigned token accepted (legacy). "
                "Token will have no tenant access. "
                "Re-mint with CONTEXTUNITY_SECRET_KEY for signed tokens."
            )
        return ContextToken(
            token_id=data["token_id"],
            permissions=tuple(data.get("permissions", [])),
            allowed_tenants=(),  # Legacy tokens get no tenant access
            exp_unix=data.get("exp_unix"),
        )
    except (base64.binascii.Error, json.JSONDecodeError, KeyError, UnicodeDecodeError):
        pass

    # Fallback: plain token_id (legacy behavior for backward compatibility)
    return ContextToken(token_id=token_str, permissions=())


__all__ = [
    # gRPC utilities
    "extract_token_from_grpc_metadata",
    "create_grpc_metadata_with_token",
    # HTTP utilities
    "extract_token_from_http_request",
    "create_http_headers_with_token",
    # SDK utilities
    "TokenMetadataInterceptor",
    # Serialization
    "serialize_token",
    "parse_token_string",
    # Constants
    "GRPC_AUTH_HEADER",
    "GRPC_TOKEN_HEADER",
    "HTTP_AUTH_HEADER",
    "HTTP_TOKEN_HEADER",
]
