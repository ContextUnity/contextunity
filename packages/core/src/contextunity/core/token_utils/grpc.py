"""gRPC token utilities — extract, verify, and inject ContextTokens in gRPC metadata.
Used by service interceptors to deserialize ``authorization`` metadata into
validated ``ContextToken`` instances.
"""

from __future__ import annotations

from collections.abc import Callable

import grpc

from ..exceptions import ConfigurationError
from ..logging import get_contextunit_logger
from ..signing import AuthBackend
from ..tokens import ContextToken
from .serialization import parse_token_string, verify_token_string

logger = get_contextunit_logger(__name__)

# gRPC metadata keys
GRPC_AUTH_HEADER = "authorization"

TokenProvider = ContextToken | str | Callable[[], ContextToken | str]


def _normalize_auth_header(value: str | bytes | object) -> str:
    """normalize auth header.

    Args:
        value (str | bytes | object): The value to store or update.

    Returns:
        str: The resulting string value.
    """
    if isinstance(value, bytes):
        return value.decode(errors="ignore")
    if isinstance(value, str):
        return value
    return ""


def extract_token_from_grpc_metadata(
    context: grpc.ServicerContext,
) -> ContextToken | None:
    """UNSAFE: Extract ContextToken from gRPC without verification.

    Args:
        context (grpc.ServicerContext): The request context payload.

    Returns:
        ContextToken | None: An instance of ContextToken | None.
    """
    try:
        metadata = dict(context.invocation_metadata())

        auth_header = _normalize_auth_header(metadata.get(GRPC_AUTH_HEADER, ""))
        if auth_header.startswith("Bearer "):
            token_str = auth_header[7:].strip()
            if token_str:
                return parse_token_string(token_str)

    except Exception as e:
        logger.warning("Failed to extract token from gRPC metadata: %s", e)

    return None


def extract_and_verify_token_from_grpc_metadata(
    context: grpc.ServicerContext,
    verifier_backend: AuthBackend,
) -> ContextToken | None:
    """Extract and securely verify ContextToken from gRPC metadata.

    Args:
        context (grpc.ServicerContext): The request context payload.
        verifier_backend (AuthBackend): The verifier backend parameter.

    Returns:
        ContextToken | None: An instance of ContextToken | None.
    """
    try:
        metadata = dict(context.invocation_metadata())

        auth_header = _normalize_auth_header(metadata.get(GRPC_AUTH_HEADER, ""))
        if auth_header.startswith("Bearer "):
            token_str = auth_header[7:].strip()
            if token_str:
                return verify_token_string(token_str, verifier_backend)

    except Exception as e:
        logger.warning("Failed to verify token from gRPC metadata: %s", e)

    return None


def create_grpc_metadata_with_token(
    token: ContextToken | str | None = None,
    additional_metadata: list[tuple[str, str]] | None = None,
    backend: AuthBackend | None = None,
) -> list[tuple[str, str]]:
    """Create gRPC metadata list with token.

    Args:
        token (ContextToken | str | None): The security token for authentication.
        additional_metadata (list[tuple[str, str]] | None): The additional metadata parameter.
        backend (AuthBackend | None): The backend parameter.

    Returns:
        list[tuple[str, str]]: A list of list[tuple[str, str]].

    Raises:
        ConfigurationError: If configuration parameters are invalid.
    """
    if backend is None:
        raise ConfigurationError("create_grpc_metadata_with_token requires an AuthBackend")

    if token is not None:
        metadata = backend.create_grpc_metadata(token)
    else:
        metadata = backend.get_auth_metadata()

    if additional_metadata:
        metadata.extend(additional_metadata)

    return metadata


def resolve_client_metadata(token_provider: TokenProvider) -> list[tuple[str, str]]:
    """Resolve a token provider into a gRPC metadata list.

    Args:
        token_provider (TokenProvider): The token provider parameter.

    Returns:
        list[tuple[str, str]]: A list of list[tuple[str, str]].
    """
    actual_token: ContextToken | str
    if isinstance(token_provider, ContextToken | str):
        actual_token = token_provider
    else:
        actual_token = token_provider()

    from ..signing import get_signing_backend

    backend = get_signing_backend()

    return backend.create_grpc_metadata(actual_token)
