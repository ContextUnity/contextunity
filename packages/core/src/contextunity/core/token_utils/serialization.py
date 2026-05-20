"""Token parsing and verification utilities."""

from __future__ import annotations

import base64
import json
from typing import Optional, Protocol, runtime_checkable

from ..exceptions import ConfigurationError
from ..logging import get_contextunit_logger
from ..tokens import ContextToken

logger = get_contextunit_logger(__name__)


@runtime_checkable
class _SerializedToken(Protocol):
    """Represent and manage Serialized Token logic within the system."""

    def serialize(self) -> str:
        """Serialize the token into a transmittable string format.

        Returns:
            str: The resulting string value.
        """
        ...


@runtime_checkable
class LocalSigningBackend(Protocol):
    """Protocol for components capable of locally signing cryptographic payloads."""

    def sign(self, payload: bytes) -> _SerializedToken:
        """Sign a raw byte payload and return a serialized token object.

        Args:
            payload: The raw byte representation of the token to be signed.

        Returns:
            A serialized token object that can be encoded as a string.
        """
        ...


@runtime_checkable
class TokenVerifier(Protocol):
    """Protocol for components capable of verifying cryptographic token signatures."""

    def verify(self, token_str: str) -> bytes | None:
        """Verify the cryptographic signature of a token string.

        Args:
            token_str: The full serialized token string, e.g., 'kid.payload.sig'.

        Returns:
            The decoded bytes payload if verification succeeds, or None if invalid.
        """
        ...


def serialize_token(
    token: ContextToken,
    *,
    backend: LocalSigningBackend,
) -> str:
    """Serialize ContextToken to string for network transmission.

    Args:
        token (ContextToken): The security token for authentication.

    Returns:
        str: The resulting string value.

    Raises:
        ConfigurationError: If configuration parameters are invalid.
    """
    data: dict[str, str | list[str] | float | None] = {
        "token_id": token.token_id,
        "permissions": list(token.permissions),
        "provenance": list(token.provenance),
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
    if not isinstance(backend, LocalSigningBackend):
        raise ConfigurationError(f"Backend {backend.__class__.__name__} does not support local signing")
    signed = backend.sign(payload)
    return signed.serialize()


def verify_token_string(
    token_str: str,
    verifier_backend: TokenVerifier,
) -> Optional[ContextToken]:
    """Securely verify token string and parse it.

    Args:
        token_str (str): The raw string representation of the token.
        verifier_backend (TokenVerifier): The verifier backend parameter.

    Returns:
        Optional[ContextToken]: An instance of Optional[ContextToken].
    """
    if not token_str or not token_str.strip():
        return None

    token_str = token_str.strip()
    if token_str.startswith("Bearer "):
        token_str = token_str[7:].strip()

    verified_payload = verifier_backend.verify(token_str)
    if verified_payload is None:
        token_preview = None
        try:
            parsed = parse_token_string(token_str)
            if parsed:
                token_preview = f"tenant={parsed.allowed_tenants}, id={parsed.token_id}"
        except Exception:
            pass
        logger.warning(f"Token signature verification failed. Rejecting token. [Preview: {token_preview}]")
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
            provenance=tuple(data.get("provenance", data.get("trail", data.get("delegation_chain", [])))),
        )
    except (json.JSONDecodeError, KeyError, UnicodeDecodeError):
        logger.warning("Failed to decode token payload after verification")
        return None


def parse_token_string(token_str: str) -> Optional[ContextToken]:
    """UNSAFE: Parse serialized token string back to ContextToken WITHOUT VERIFICATION.

    Args:
        token_str (str): The raw string representation of the token.

    Returns:
        Optional[ContextToken]: An instance of Optional[ContextToken].
    """
    if not token_str or not token_str.strip():
        return None

    token_str = token_str.strip()
    if token_str.startswith("Bearer "):
        token_str = token_str[7:].strip()

    parts = token_str.rsplit(".", 2)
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
                provenance=tuple(data.get("provenance", data.get("trail", data.get("delegation_chain", [])))),
            )
        except Exception:
            pass

    # Fallback: plain token_id
    return ContextToken(token_id=token_str, permissions=())
