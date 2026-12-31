"""Token parsing and verification utilities."""

from __future__ import annotations

import base64
from collections.abc import Callable, Mapping
from json import JSONDecodeError
from typing import Protocol, TypeGuard, runtime_checkable

from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.types import JsonValue, is_json_dict, is_json_value
from pydantic import ValidationError

from ..engram_service_binding import EngramServiceBinding, is_finite_timestamp
from ..logging import get_contextunit_logger
from ..tokens import ContextToken, PlatformBound, ProjectBinding, ProjectBound
from .contracts import TokenPayloadDict, TokenSessionDict, is_token_payload_dict
from .identity import TokenKind, validate_wire_token_id

logger = get_contextunit_logger(__name__)


@runtime_checkable
class _SerializedToken(Protocol):
    """Represent and manage Serialized Token logic within the system."""

    def serialize(self) -> str: ...


@runtime_checkable
class LocalSigningBackend(Protocol):
    """Protocol for components capable of locally signing cryptographic payloads."""

    def sign(self, payload: bytes) -> _SerializedToken: ...


@runtime_checkable
class TokenVerifier(Protocol):
    """Protocol for components capable of verifying cryptographic token signatures."""

    def verify(self, token_str: str) -> bytes | None: ...


def _string_tuple(values: list[str] | None) -> tuple[str, ...]:
    return tuple(values) if values is not None else ()


def _parse_json(raw: bytes | str) -> JsonValue:
    """Parse verified token bytes through the L1/L2 JSON boundary."""
    loaded = json_loads(raw)
    if is_json_value(loaded):
        return loaded
    return repr(loaded)


def _project_binding_from_payload(data: TokenPayloadDict | TokenSessionDict) -> ProjectBinding | None:
    """Parse the closed signed binding; absence remains legacy-unbound."""
    raw = data.get("project_binding")
    if raw is None:
        return None
    kind = raw.get("kind")
    project_id = raw.get("project_id")
    if kind == "project":
        if not isinstance(project_id, str):
            raise ValueError("ProjectBound token binding requires a string project_id")
        return ProjectBound(project_id)
    if kind == "platform":
        if project_id is not None:
            raise ValueError("PlatformBound token binding requires project_id=null")
        return PlatformBound()
    raise ValueError("Token project binding has an unknown kind")


def _project_binding_payload(binding: ProjectBinding) -> dict[str, JsonValue]:
    if isinstance(binding, ProjectBound):
        return {"kind": "project", "project_id": binding.project_id}
    return {"kind": "platform", "project_id": None}


def _identity_from_payload(data: TokenPayloadDict | TokenSessionDict) -> tuple[str, TokenKind | None]:
    """Parse ``token_id`` and the signed kind; a present but unknown kind fails closed."""
    token_id = data.get("token_id")
    if not isinstance(token_id, str):
        raise ValueError("token payload missing token_id")
    token_kind = TokenKind(data.get("token_kind")) if "token_kind" in data else None
    return validate_wire_token_id(token_id, token_kind=token_kind), token_kind


def _is_str(value: object) -> TypeGuard[str]:
    return isinstance(value, str)


def _optional_claim[T](
    data: Mapping[str, object],
    key: str,
    guard: Callable[[object], TypeGuard[T]],
    error_message: str,
) -> T | None:
    """Return a validated optional claim when present; reject present null or wrong-typed values."""
    if key not in data:
        return None
    raw = data[key]
    if not guard(raw):
        raise ValueError(error_message)
    return raw


def token_from_payload_dict(data: TokenPayloadDict) -> ContextToken:
    """Build a ContextToken from a decoded payload mapping.

    Raises:
        ValueError: The token ID, kind, binding, iat, or revocation_id claims are not admitted.
    """
    token_id, token_kind = _identity_from_payload(data)

    provenance_raw = data.get("provenance")
    if provenance_raw is None:
        provenance_raw = data.get("trail")
    if provenance_raw is None:
        provenance_raw = data.get("delegation_chain")
    service_binding = None
    if "service_binding" in data:
        binding_payload = data.get("service_binding")
        if not is_json_dict(binding_payload):
            raise ValueError("Token service binding must be a JSON object")
        service_binding = EngramServiceBinding.model_validate(binding_payload)

    return ContextToken(
        token_id=token_id,
        token_kind=token_kind,
        project_binding=_project_binding_from_payload(data),
        permissions=_string_tuple(data.get("permissions")),
        allowed_tenants=_string_tuple(data.get("allowed_tenants")),
        exp_unix=data.get("exp_unix"),
        iat=_optional_claim(data, "iat", is_finite_timestamp, "Token iat must be a finite numeric timestamp"),
        revocation_id=_optional_claim(data, "revocation_id", _is_str, "Token revocation_id must be a string"),
        user_id=data.get("user_id"),
        agent_id=data.get("agent_id"),
        user_namespace=data.get("user_namespace", "default"),
        provenance=_string_tuple(provenance_raw),
        service_binding=service_binding,
    )


def token_from_session_dict(data: TokenSessionDict) -> ContextToken:
    """Build a ContextToken from session-stored token data.

    Raises:
        ValueError: The token ID, kind, binding, or iat claims are not admitted.
    """
    token_id, token_kind = _identity_from_payload(data)
    return ContextToken(
        token_id=token_id,
        token_kind=token_kind,
        project_binding=_project_binding_from_payload(data),
        permissions=_string_tuple(data.get("permissions")),
        allowed_tenants=_string_tuple(data.get("allowed_tenants")),
        exp_unix=data.get("exp_unix"),
        iat=_optional_claim(data, "iat", is_finite_timestamp, "Token iat must be a finite numeric timestamp"),
        user_id=data.get("user_id"),
        user_namespace=data.get("user_namespace") or "default",
        agent_id=data.get("agent_id", ""),
        provenance=_string_tuple(data.get("provenance")),
    )


def token_to_payload_dict(token: ContextToken) -> dict[str, JsonValue]:
    """Encode a ContextToken as the canonical wire payload mapping.

    Raises:
        ValueError: The service binding does not serialize to a JSON object.
    """
    data: dict[str, JsonValue] = {
        "token_id": token.token_id,
        "permissions": list(token.permissions),
        "provenance": list(token.provenance),
    }
    if token.token_kind is not None:
        data["token_kind"] = token.token_kind.value
    if token.project_binding is not None:
        data["project_binding"] = _project_binding_payload(token.project_binding)
    if token.service_binding is not None:
        binding_payload = token.service_binding.model_dump(mode="json")
        if not is_json_dict(binding_payload):
            raise ValueError("Token service binding did not serialize to a JSON object")
        data["service_binding"] = binding_payload
    if token.allowed_tenants:
        data["allowed_tenants"] = list(token.allowed_tenants)
    if token.exp_unix is not None:
        data["exp_unix"] = token.exp_unix
    if token.iat is not None:
        data["iat"] = token.iat
    if token.revocation_id:
        data["revocation_id"] = token.revocation_id
    if token.user_id:
        data["user_id"] = token.user_id
    if token.agent_id:
        data["agent_id"] = token.agent_id
    if token.user_namespace != "default":
        data["user_namespace"] = token.user_namespace
    return data


def serialize_token(
    token: ContextToken,
    *,
    backend: LocalSigningBackend,
) -> str:
    """Serialize ContextToken to string for network transmission."""
    payload = json_dumps(token_to_payload_dict(token), sort_keys=True).encode()
    signed = backend.sign(payload)
    return signed.serialize()


def verify_token_string(
    token_str: str,
    verifier_backend: TokenVerifier,
    *,
    allow_expired: bool = False,
) -> ContextToken | None:
    """Verify a serialized token's signature, parse it, and reject expired tokens.

    Args:
        token_str: Serialized token, optionally prefixed with ``Bearer``.
        verifier_backend: Backend that checks the signature and returns the payload.
        allow_expired: Return a signature-verified token even when ``exp_unix``
            has passed. Only ``ServicePermissionInterceptor`` sets it, because it
            enforces expiry itself with a distinct ``token expired`` denial.

    Returns:
        The verified token, or ``None`` when the signature or payload is invalid,
        ``exp_unix`` is not a finite number, or the token is expired. Revocation is not checked here; async callers
        use ``contextunity.core.security.backend_resolver.is_token_revoked``.
    """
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
        decoded = _parse_json(verified_payload)
        if not is_token_payload_dict(decoded):
            logger.warning("Failed to decode token payload after verification")
            return None
        token = token_from_payload_dict(decoded)
    except (JSONDecodeError, UnicodeDecodeError, ValidationError, ValueError):
        logger.warning("Failed to decode token payload after verification")
        return None
    if token.exp_unix is not None and not is_finite_timestamp(token.exp_unix):
        logger.warning("Token has a malformed exp_unix. Rejecting token.")
        return None
    if not allow_expired and token.is_expired():
        logger.warning("Token is expired. Rejecting token.")
        return None
    return token


def parse_token_string(token_str: str) -> ContextToken | None:
    """UNSAFE: Parse serialized token string back to ContextToken WITHOUT VERIFICATION."""
    if not token_str or not token_str.strip():
        return None

    token_str = token_str.strip()
    if token_str.startswith("Bearer "):
        token_str = token_str[7:].strip()

    parts = token_str.rsplit(".", 2)
    if len(parts) >= 2:
        try:
            payload_idx = 1 if len(parts) == 3 else 0
            decoded = base64.b64decode(parts[payload_idx])
            data_obj = _parse_json(decoded)
            if is_token_payload_dict(data_obj):
                return token_from_payload_dict(data_obj)
        except Exception:
            pass

    return None
