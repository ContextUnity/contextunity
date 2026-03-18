"""Centralized token handling utilities for ContextUnity services.

This module provides unified token extraction and forwarding for:
- gRPC services (metadata)
- HTTP services (headers)
- SDK clients (metadata injection)

Tokens must be explicitly verified using `verify_token_string` or
`extract_and_verify_token_from_grpc_metadata`. Using `parse_token_string`
for security decisions is FORBIDDEN.
"""

from __future__ import annotations

import base64
import json
from typing import Optional

import grpc

from .logging import get_context_unit_logger
from .signing import AuthBackend
from .tokens import ContextToken

logger = get_context_unit_logger(__name__)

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
    """UNSAFE: Extract ContextToken from gRPC without verification.

    FOR LOGGING ONLY. Security guards MUST use extract_and_verify_token_from_grpc_metadata().
    """
    try:
        metadata = dict(context.invocation_metadata())

        auth_header = metadata.get(GRPC_AUTH_HEADER, "")
        if auth_header.startswith("Bearer "):
            token_str = auth_header[7:].strip()
            if token_str:
                return parse_token_string(token_str)

        token_str = metadata.get(GRPC_TOKEN_HEADER, "").strip()
        if token_str:
            return parse_token_string(token_str)
    except Exception as e:
        logger.warning("Failed to extract token from gRPC metadata: %s", e)

    return None


def extract_and_verify_token_from_grpc_metadata(
    context: grpc.ServicerContext,
    verifier_backend: AuthBackend,
) -> Optional[ContextToken]:
    """Extract and securely verify ContextToken from gRPC metadata."""
    try:
        metadata = dict(context.invocation_metadata())

        auth_header = metadata.get(GRPC_AUTH_HEADER, "")
        if auth_header.startswith("Bearer "):
            token_str = auth_header[7:].strip()
            if token_str:
                return verify_token_string(token_str, verifier_backend)

        token_str = metadata.get(GRPC_TOKEN_HEADER, "").strip()
        if token_str:
            return verify_token_string(token_str, verifier_backend)
    except Exception as e:
        logger.warning("Failed to verify token from gRPC metadata: %s", e)

    return None


def create_grpc_metadata_with_token(
    token: Optional[ContextToken] = None,
    additional_metadata: Optional[list[tuple[str, str]]] = None,
    backend: Optional[AuthBackend] = None,
) -> list[tuple[str, str]]:
    """Create gRPC metadata list with token.

    If backend is provided, prefers backend.get_auth_metadata().
    Otherwise falls back to serialize_token (requires AuthBackend if token passed).
    """
    metadata = []

    if backend is not None:
        if token is not None:
            metadata.append(("authorization", f"Bearer {serialize_token(token, backend=backend)}"))
        else:
            metadata.extend(backend.get_auth_metadata())
    elif token:
        # Fallback for manual token passing (needs backend to sign)
        # We assume if no backend is provided, we can't sign it.
        # This function should really only be used with backend now.
        raise ValueError("create_grpc_metadata_with_token requires a backend to sign the token")

    if additional_metadata:
        metadata.extend(additional_metadata)

    return metadata


# =========================================
# HTTP Token Utilities
# =========================================


def extract_token_string_from_http_request(request) -> str:
    """Extract serialized token string from HTTP request headers/session."""
    if hasattr(request, "META"):
        auth_header = request.META.get(HTTP_AUTH_HEADER, "")
        if auth_header.startswith("Bearer "):
            token_str = auth_header[7:].strip()
            if token_str:
                return token_str

        token_str = request.META.get(f"HTTP_{HTTP_TOKEN_HEADER.upper().replace('-', '_')}", "")
        if token_str:
            return str(token_str).strip()

    if hasattr(request, "headers"):
        auth_header = request.headers.get("authorization", "")
        if auth_header.startswith("Bearer "):
            token_str = auth_header[7:].strip()
            if token_str:
                return token_str

        token_str = request.headers.get(HTTP_TOKEN_HEADER.lower(), "")
        if token_str:
            return str(token_str).strip()

    if hasattr(request, "session"):
        token_data = request.session.get("context_token")
        if isinstance(token_data, str) and token_data.strip():
            return token_data.strip()

    return ""


def extract_token_from_http_request(request) -> Optional[ContextToken]:
    """UNSAFE: Extract ContextToken from HTTP request without verification."""
    try:
        token_str = extract_token_string_from_http_request(request)
        if token_str:
            return parse_token_string(token_str)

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

        if hasattr(request, "context_token"):
            token = request.context_token
            if isinstance(token, ContextToken):
                return token

    except Exception as e:
        logger.warning("Failed to extract token from HTTP request: %s", e)

    return None


def _fetch_public_key_from_shield_sync(
    project_id: str,
    kid: str,
    shield_url: str,
    *,
    service_name: str,
) -> tuple[str, str]:
    """Synchronously fetch a project's public key from Shield."""
    from google.protobuf.json_format import MessageToDict

    from . import context_unit_pb2, shield_pb2_grpc
    from .grpc_utils import create_channel_sync
    from .permissions import Permissions
    from .sdk.context_unit import ContextUnit as PydanticUnit
    from .signing import get_signing_backend
    from .tokens import mint_service_token

    channel = create_channel_sync(shield_url)
    try:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        backend = get_signing_backend(project_id=service_name.lower())
        token = mint_service_token(
            f"{service_name.lower()}-shield-public-key-http",
            permissions=(Permissions.SHIELD_PROJECT_KEY_READ,),
            allowed_tenants=(project_id,),
        )
        metadata = create_grpc_metadata_with_token(token=token, backend=backend)
        req = PydanticUnit(
            payload={"project_id": project_id},
            provenance=[f"{service_name.lower()}:http:fetch_public_key"],
        ).to_protobuf(context_unit_pb2)
        response = stub.GetProjectPublicKey(req, metadata=metadata, timeout=10.0)
        response_dict = MessageToDict(response.payload)
        public_key_b64 = response_dict.get("publicKeyB64") or response_dict.get("public_key_b64", "")
        returned_kid = response_dict.get("kid", kid)
        if not public_key_b64:
            raise RuntimeError(f"Shield returned empty public key for project '{project_id}'")
        return public_key_b64, returned_kid
    finally:
        channel.close()


def build_verifier_backend_from_token_string(
    token_str: str,
    *,
    shield_url: str = "",
    service_name: str = "service",
):
    """Build a verifier backend from a serialized token string."""
    parts = token_str.strip().split(".")
    if len(parts) != 3:
        return None

    kid = parts[0]
    if ":" not in kid:
        logger.warning("Rejecting token with legacy non-composite kid: %s", kid)
        return None

    project_id, key_version = kid.split(":", 1)

    from .discovery import get_project_key

    key_data = get_project_key(project_id) or {}

    if "session" in key_version:
        public_key_b64 = key_data.get("public_key_b64")
        if not public_key_b64 and shield_url:
            try:
                public_key_b64, returned_kid = _fetch_public_key_from_shield_sync(
                    project_id,
                    kid,
                    shield_url,
                    service_name=service_name,
                )
                from .discovery import update_project_public_key

                update_project_public_key(project_id, public_key_b64, returned_kid)
            except Exception as e:
                logger.warning("Failed to fetch public key from Shield for %s: %s", kid, e)
                return None

        if public_key_b64:
            try:
                from contextshield.signing import Ed25519Backend

                return Ed25519Backend(public_key_b64=public_key_b64, kid=kid)
            except ImportError:
                logger.error("contextshield not installed, cannot verify Ed25519 tokens")
                return None
        return None

    secret = key_data.get("project_secret")
    if not secret:
        return None

    from .signing import HmacBackend

    return HmacBackend(project_id, secret)


def extract_and_verify_token_from_http_request(
    request,
    verifier_backend: AuthBackend | None = None,
    *,
    shield_url: str = "",
    service_name: str = "service",
) -> Optional[ContextToken]:
    """Extract and securely verify ContextToken from HTTP request."""
    try:
        token_str = extract_token_string_from_http_request(request)
        if not token_str:
            if hasattr(request, "context_token") and isinstance(request.context_token, ContextToken):
                return request.context_token
            return None

        backend = verifier_backend or build_verifier_backend_from_token_string(
            token_str,
            shield_url=shield_url,
            service_name=service_name,
        )
        if backend is None:
            logger.warning("No verifier backend available for HTTP token")
            return None
        return verify_token_string(token_str, backend)
    except Exception as e:
        logger.warning("Failed to verify token from HTTP request: %s", e)
        return None


def create_http_headers_with_token(
    token: Optional[ContextToken] = None,
    additional_headers: Optional[dict[str, str]] = None,
    backend: Optional[AuthBackend] = None,
) -> dict[str, str]:
    """Create HTTP headers dict with token metadata."""
    headers = {}

    if backend is not None:
        if token is not None:
            headers["Authorization"] = f"Bearer {serialize_token(token, backend=backend)}"
        else:
            for k, v in backend.get_auth_metadata():
                headers[k.title()] = v
    elif token:
        raise ValueError("create_http_headers_with_token requires a backend")

    if additional_headers:
        headers.update(additional_headers)

    return headers


# =========================================
# SDK Client Utilities
# =========================================


class TokenMetadataInterceptor(grpc.aio.UnaryUnaryClientInterceptor):
    """gRPC interceptor to automatically inject token into metadata."""

    def __init__(self, token: Optional[ContextToken] = None, backend: Optional[AuthBackend] = None):
        self.token = token
        self.backend = backend

    async def intercept_unary_unary(self, continuation, client_call_details, request):
        if self.token or self.backend:
            metadata = create_grpc_metadata_with_token(token=self.token, backend=self.backend)
            if client_call_details.metadata:
                metadata.extend(client_call_details.metadata)
            client_call_details = client_call_details._replace(metadata=metadata)
        return await continuation(client_call_details, request)


# =========================================
# Token Parsing and Verification
# =========================================


def serialize_token(
    token: ContextToken,
    *,
    backend: AuthBackend,
) -> str:
    """Serialize ContextToken to string for network transmission."""
    data = {
        "token_id": token.token_id,
        "permissions": list(token.permissions),
    }
    if token.allowed_tenants:
        data["allowed_tenants"] = list(token.allowed_tenants)
    if token.exp_unix is not None:
        data["exp_unix"] = token.exp_unix
    if token.revocation_id:
        data["revocation_id"] = token.revocation_id
    if token.user_id:
        data["user_id"] = token.user_id
    if token.agent_id:
        data["agent_id"] = token.agent_id
    if token.user_namespace != "default":
        data["user_namespace"] = token.user_namespace

    payload = json.dumps(data, sort_keys=True).encode()
    if not hasattr(backend, "sign"):
        raise RuntimeError(f"Backend {backend.__class__.__name__} does not support local signing")
    signed = backend.sign(payload)
    return signed.serialize()


def verify_token_string(
    token_str: str,
    verifier_backend: AuthBackend,
) -> Optional[ContextToken]:
    """Securely verify token string and parse it."""
    if not token_str or not token_str.strip():
        return None

    token_str = token_str.strip()
    if token_str.startswith("Bearer "):
        token_str = token_str[7:].strip()

    verified_payload = verifier_backend.verify(token_str)
    if verified_payload is None:
        logger.warning("Token signature verification failed. Rejecting token.")
        return None

    try:
        data = json.loads(verified_payload)
        return ContextToken(
            token_id=data["token_id"],
            permissions=tuple(data.get("permissions", [])),
            allowed_tenants=tuple(data.get("allowed_tenants", [])),
            exp_unix=data.get("exp_unix"),
            revocation_id=data.get("revocation_id"),
            user_id=data.get("user_id"),
            agent_id=data.get("agent_id"),
            user_namespace=data.get("user_namespace", "default"),
        )
    except (json.JSONDecodeError, KeyError, UnicodeDecodeError):
        logger.warning("Failed to decode token payload after verification")
        return None


def parse_token_string(token_str: str) -> Optional[ContextToken]:
    """UNSAFE: Parse serialized token string back to ContextToken WITHOUT VERIFICATION.

    FOR LOGGING ONLY.
    """
    if not token_str or not token_str.strip():
        return None

    token_str = token_str.strip()
    if token_str.startswith("Bearer "):
        token_str = token_str[7:].strip()

    parts = token_str.split(".")
    # if it's new signed format: kid.payload.signature
    if len(parts) >= 2:
        try:
            payload_idx = 1 if len(parts) == 3 else 0
            decoded = base64.b64decode(parts[payload_idx])
            data = json.loads(decoded)
            return ContextToken(
                token_id=data["token_id"],
                permissions=tuple(data.get("permissions", [])),
                allowed_tenants=tuple(data.get("allowed_tenants", [])),
                exp_unix=data.get("exp_unix"),
                revocation_id=data.get("revocation_id"),
                user_id=data.get("user_id"),
                agent_id=data.get("agent_id"),
                user_namespace=data.get("user_namespace", "default"),
            )
        except Exception:
            pass

    # Fallback: plain token_id
    return ContextToken(token_id=token_str, permissions=())


__all__ = [
    # gRPC utilities
    "extract_token_from_grpc_metadata",
    "extract_and_verify_token_from_grpc_metadata",
    "create_grpc_metadata_with_token",
    # HTTP utilities
    "extract_token_string_from_http_request",
    "extract_token_from_http_request",
    "extract_and_verify_token_from_http_request",
    "build_verifier_backend_from_token_string",
    "create_http_headers_with_token",
    # SDK utilities
    "TokenMetadataInterceptor",
    # Serialization and Verification
    "serialize_token",
    "parse_token_string",
    "verify_token_string",
    # Constants
    "GRPC_AUTH_HEADER",
    "GRPC_TOKEN_HEADER",
    "HTTP_AUTH_HEADER",
    "HTTP_TOKEN_HEADER",
]
