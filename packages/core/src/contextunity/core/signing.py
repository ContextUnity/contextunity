"""Signing backend interface for ContextUnity.
Provides the AuthBackend protocol — the interface that signing implementations
must satisfy. Actual implementations live in contextunity.shield (Pro) and here.
contextunity.core (public) provides:
- AuthBackend Protocol (interface)
- SignedPayload dataclass (wire format)
- HmacBackend (OpenSource symmetric mode)
- SessionTokenBackend (Enterprise mode via Shield)
- get_signing_backend() factory
Security is ALWAYS enabled. The legacy UnsignedBackend is removed.
Wire format for HMAC: kid.payload_b64.signature_b64
Wire format for Ed25519: kid.payload_b64.signature_b64
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from .tokens import ContextToken

from .exceptions import ConfigurationError, SecurityError
from .logging import get_contextunit_logger

logger = get_contextunit_logger(__name__)

# =========================================
# Data types
# =========================================


@dataclass(frozen=True)
class SignedPayload:
    """Result of a signing operation."""

    payload: str
    signature: str
    kid: str
    algorithm: str

    def serialize(self) -> str:
        """Serialize the signed payload to the standard 3-part wire format.

        The format is: ``{key_id}.{base64_payload}.{base64_signature}``.

        Returns:
            str: The dot-separated serialized payload string.
        """
        return f"{self.kid}.{self.payload}.{self.signature}"


# =========================================
# Protocol
# =========================================


@runtime_checkable
class VerifierBackend(Protocol):
    """Protocol for backends that can verify tokens."""

    def verify(self, token_str: str) -> bytes | None:
        """Verify a serialized token string and extract its raw payload.

        Args:
            token_str: The dot-separated serialized token string.

        Returns:
            bytes | None: The raw decrypted/verified payload bytes, or None
            if verification failed.
        """
        ...


@runtime_checkable
class AuthBackend(Protocol):
    """Protocol for all authentication/signing backends.

    Implementations must provide:
    - algorithm: string identifier (e.g. "hmac", "ed25519", "kms")
    - active_kid: current key identifier for rotation
    - project_id: the project this backend belongs to
    - get_auth_metadata(): generating token and metadata for gRPC/HTTP
    - verify(): verify and return payload, or None if invalid
    """

    @property
    def algorithm(self) -> str:
        """Get the signing algorithm identifier (e.g., 'hmac', 'session_token').

        Returns:
            str: The algorithm name.
        """
        ...

    @property
    def active_kid(self) -> str:
        """Get the key identifier used for the active signing key.

        Returns:
            str: The active key identifier (KID).
        """
        ...

    @property
    def project_id(self) -> str:
        """Get the identifier of the project associated with this backend.

        Returns:
            str: The project identifier.
        """
        ...

    def get_auth_metadata(self) -> list[tuple[str, str]]:
        """Generate gRPC authentication metadata containing a serialized authorization token.

        Returns:
            list[tuple[str, str]]: A list of gRPC metadata tuples, typically containing
            the "authorization" key with a Bearer token value.
        """
        ...

    def create_grpc_metadata(self, token: "ContextToken | str") -> list[tuple[str, str]]:
        """Serialize a specific token or raw token string into gRPC metadata.

        Args:
            token: The ContextToken instance or serialized token string to wrap.

        Returns:
            list[tuple[str, str]]: A list of gRPC metadata tuples containing the token.
        """
        ...

    def verify(self, token_str: str) -> bytes | None:
        """Verify token and return raw payload bytes.

        Args:
            token_str: Serialized token string (kid.payload.signature).

        Returns:
            bytes | None: Raw payload bytes if valid, None if verification fails.
        """
        ...


# =========================================
# Enterprise Session Token Backend
# =========================================


class SessionTokenBackend:
    """Enterprise mode backend using Shield-issued session tokens.

    Does not sign locally. Relies on Shield to issue short-lived
    session tokens signed dynamically via PKI (Ed25519).
    """

    def __init__(
        self,
        project_id: str,
        session_token: str,
        kid: str,
        expires_at: float,
        shield_url: str,
        hmac_backend: HmacBackend,
    ):
        """Initialize the enterprise session token backend.

        Args:
            project_id: The identifier of the project this token belongs to.
            session_token: The initial Shield-issued Ed25519 session token.
            kid: The Key ID associated with the session token.
            expires_at: Unix timestamp when the token expires.
            shield_url: gRPC URL of the Shield service for token renewal.
            hmac_backend: Fallback backend used strictly to authenticate refresh requests.
        """
        self._project_id = project_id
        self._token = session_token
        self._kid = kid
        self._expires_at = expires_at
        self._shield_url = shield_url
        self._hmac_backend = hmac_backend

    @property
    def algorithm(self) -> str:
        """Get the signing algorithm identifier.

        Returns:
            str: Always returns "session_token".
        """
        return "session_token"

    @property
    def project_id(self) -> str:
        """Get the project ID associated with this session token.

        Returns:
            str: The project identifier.
        """
        return self._project_id

    @property
    def active_kid(self) -> str:
        """Get the active key ID associated with this session token.

        Returns:
            str: The active key identifier (KID).
        """
        return self._kid

    def get_auth_metadata(self) -> list[tuple[str, str]]:
        """Retrieve gRPC authentication metadata, lazily refreshing the session token if close to expiry.

        Checks expiration time and requests a new session token from Shield
        if less than 5 minutes remain on the current token.

        Returns:
            list[tuple[str, str]]: A list containing the "authorization" gRPC metadata header.
        """
        # Refresh if less than 5 minutes remaining
        if time.time() > self._expires_at - 300:
            try:
                new_token, new_kid, new_exp = _request_session_token(
                    self._project_id, self._shield_url, self._hmac_backend
                )
                self.update_token(new_token, new_kid, new_exp)
                logger.debug("Successfully refreshed session token for %s", self._project_id)
            except Exception as e:
                logger.error("Failed to refresh session token: %s", e)
                # Keep using old token and hope it hasn't hard-expired yet

        return [("authorization", f"Bearer {self._token}")]

    def create_grpc_metadata(self, token: "ContextToken | str") -> list[tuple[str, str]]:
        """Prepare gRPC authorization metadata for a specific token under Enterprise mode.

        If a ContextToken object is passed, requests an attenuated session token
        from Shield with the specified claims.

        Args:
            token: The token or token string to place into metadata.

        Returns:
            list[tuple[str, str]]: A list containing the "authorization" header.
        """
        if isinstance(token, str):
            if not token.startswith("Bearer "):
                return [("authorization", f"Bearer {token}")]
            return [("authorization", token)]

        # Exchange requested per-call claims for a Shield-signed token.
        new_token, new_kid, new_exp = _request_session_token(
            self._project_id,
            self._shield_url,
            self._hmac_backend,
            requested_token=token,
        )
        return [("authorization", f"Bearer {new_token}")]

    def update_token(self, new_token: str, new_kid: str, expires_at: float) -> None:
        """Replace the cached session token and update metadata with fresh values from Shield.

        Args:
            new_token: The new session token string.
            new_kid: The key identifier for the new token.
            expires_at: Unix timestamp indicating when the new token expires.
        """
        self._token = new_token
        self._kid = new_kid
        self._expires_at = expires_at

    def verify(self, token_str: str) -> bytes | None:
        """Verify the given token string (not supported by this backend).

        Asymmetric session tokens must be verified server-side using the `Ed25519Backend`.

        Args:
            token_str: The serialized token string.

        Raises:
            NotImplementedError: Always raised, as local verification is not supported.
        """
        raise NotImplementedError("SessionTokenBackend only issues metadata, for verification use Ed25519Backend.")


# =========================================
# HMAC mode (basic open source security)
# =========================================


class HmacBackend:
    """Symmetric HMAC-SHA256 signing backend for ContextUnity Basic (OpenSource).

    Requires a project secret known to both the project and the Router.
    """

    def __init__(self, project_id: str, project_secret: str, kid: str = "hmac-001"):
        """Initialize the HMAC symmetric signing backend.

        Args:
            project_id: The project identifier.
            project_secret: The shared symmetric secret used for HMAC-SHA256 operations.
            kid: The base Key ID suffix, used for key rotation tracking.

        Raises:
            ConfigurationError: If `project_secret` is empty or not provided.
        """
        if not project_secret:
            raise ConfigurationError("HmacBackend requires a project_secret")
        self._project_id = project_id
        self._secret = project_secret.encode()
        self._kid = f"{project_id}:{kid}"

    @property
    def algorithm(self) -> str:
        """Get the signing algorithm identifier.

        Returns:
            str: Always returns "hmac".
        """
        return "hmac"

    @property
    def project_id(self) -> str:
        """Get the project ID associated with this HMAC backend.

        Returns:
            str: The project identifier.
        """
        return self._project_id

    @property
    def secret(self) -> str:
        """Get the raw project secret as a decoded string (used during SDK bootstrap).

        Returns:
            str: The decoded project secret.
        """
        return self._secret.decode()

    @property
    def active_kid(self) -> str:
        """Get the active key identifier (KID).

        Returns:
            str: Key ID formatted as ``project_id:kid_suffix``.
        """
        return self._kid

    def sign(self, payload: bytes) -> SignedPayload:
        """Sign raw payload bytes using HMAC-SHA256.

        Args:
            payload: The raw bytes payload to sign.

        Returns:
            SignedPayload: A SignedPayload instance containing the base64-encoded
            payload and signature along with signing metadata.
        """
        payload_b64 = base64.b64encode(payload).decode()
        sig = hmac.new(self._secret, payload_b64.encode(), hashlib.sha256).digest()
        sig_b64 = base64.b64encode(sig).decode()
        return SignedPayload(
            payload=payload_b64,
            signature=sig_b64,
            kid=self._kid,
            algorithm=self.algorithm,
        )

    def verify(self, token_str: str) -> bytes | None:
        """Verify the HMAC signature of a token and return its raw payload.

        Checks the key ID, recalculates the HMAC signature of the payload segment,
        and securely compares it to the signature segment.

        Args:
            token_str: The serialized token string.

        Returns:
            bytes | None: The decoded raw payload bytes, or None if signature
            comparison fails or the format is invalid.
        """
        if not token_str or not token_str.strip():
            return None

        parts = token_str.strip().rsplit(".", 2)

        if len(parts) != 3:
            return None

        token_kid, payload_b64, sig_b64 = parts
        if token_kid != self._kid:
            logger.warning("Rejecting HMAC token with unexpected kid: %s", token_kid)
            return None

        if not sig_b64:
            return None

        try:
            expected_sig = hmac.new(self._secret, payload_b64.encode(), hashlib.sha256).digest()
            actual_sig = base64.b64decode(sig_b64)
            if not hmac.compare_digest(expected_sig, actual_sig):
                logger.warning("HMAC signature verification failed")
                return None
            return base64.b64decode(payload_b64)
        except Exception:
            logger.warning("HMAC payload base64 decode failed")
            return None

    def get_auth_metadata(self) -> list[tuple[str, str]]:
        """Mint a fresh root token and return it as gRPC authorization metadata.

        Generates a token with administrative permissions, signs it locally
        with the HMAC secret, and formats the output.

        Returns:
            list[tuple[str, str]]: A list containing the "authorization" header with Bearer token.
        """
        from .permissions import Permissions
        from .tokens import TokenBuilder

        token = TokenBuilder().mint_root(
            user_ctx={},
            permissions=[
                Permissions.SHIELD_SESSION_TOKEN_ISSUE,
                Permissions.SHIELD_PROJECT_KEY_ROTATE,
            ],
            ttl_s=3600,
            allowed_tenants=(self._project_id,),
            user_id="system",
            agent_id=f"project:{self._project_id}",
        )

        # Serialize logic (inline to avoid loop)
        import json

        data: dict[str, str | list[str] | float | None] = {
            "token_id": token.token_id,
            "permissions": list(token.permissions),
            "allowed_tenants": list(token.allowed_tenants),
            "user_id": token.user_id,
            "agent_id": token.agent_id,
            "user_namespace": token.user_namespace,
        }
        if token.exp_unix is not None:
            data["exp_unix"] = token.exp_unix
        if token.revocation_id:
            data["revocation_id"] = token.revocation_id

        payload = json.dumps(data, sort_keys=True).encode()
        signed = self.sign(payload)
        return [("authorization", f"Bearer {signed.serialize()}")]

    def create_grpc_metadata(self, token: "ContextToken | str") -> list[tuple[str, str]]:
        """Serialize a ContextToken with HMAC and return as gRPC ``authorization`` metadata.

        Args:
            token ('ContextToken | str'): The security token for authentication.

        Returns:
            list[tuple[str, str]]: A list of list[tuple[str, str]].
        """
        if isinstance(token, str):
            if not token.startswith("Bearer "):
                return [("authorization", f"Bearer {token}")]
            return [("authorization", token)]

        from contextunity.core.token_utils.serialization import serialize_token

        token_str = serialize_token(token, backend=self)
        return [("authorization", f"Bearer {token_str}")]


# =========================================
# Internal Helpers
# =========================================


def _request_session_token(
    project_id: str,
    shield_url: str,
    hmac_backend: HmacBackend,
    required_services: dict[str, bool] | None = None,
    requested_token: "ContextToken | None" = None,
) -> tuple[str, str, float]:
    """Request a signed session token from Shield via gRPC.

    Args:
        project_id: The identifier of the project.
        shield_url: The Shield gRPC service URL.
        hmac_backend: The symmetric HMAC backend.
        required_services: If provided, Shield auto-provisions the corresponding
            permissions into the project policy (additive-only, predefined map).
        requested_token: Optional token request to attenuate session token.

    Returns:
        tuple[str, str, float]: A tuple of (session_token_str, kid, expires_at_unix).

    Raises:
        SecurityError: If Shield denies the request, returns an incomplete response,
            or if a gRPC connection/communication error occurs.
    """
    from . import shield_pb2_grpc
    from .grpc_utils import create_channel_sync

    channel = create_channel_sync(shield_url)
    try:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        metadata = hmac_backend.get_auth_metadata()

        from google.protobuf.json_format import MessageToDict

        from . import contextunit_pb2
        from .sdk.contextunit import ContextUnit as PydanticUnit

        payload: dict[str, object] = {"project_id": project_id}
        if requested_token is not None:
            payload["requested_token"] = {
                "permissions": list(requested_token.permissions),
                "allowed_tenants": list(requested_token.allowed_tenants),
                "user_id": requested_token.user_id,
                "agent_id": requested_token.agent_id,
                "user_namespace": requested_token.user_namespace,
                "exp_unix": requested_token.exp_unix,
            }
        if required_services:
            # Validate: only known service names allowed (defense against compromised SDK)
            _KNOWN_SERVICES = {"router", "brain", "worker", "shield"}
            unknown = set(required_services.keys()) - _KNOWN_SERVICES
            if unknown:
                logger.warning(
                    "Shield auto-provision: rejecting unknown services %s for project '%s'",
                    unknown,
                    project_id,
                )
                required_services = {k: v for k, v in required_services.items() if k in _KNOWN_SERVICES}

            if required_services:
                payload["required_services"] = required_services
                logger.info(
                    "Shield auto-provisioning services=%s for project='%s'",
                    sorted(k for k, v in required_services.items() if v),
                    project_id,
                )

        unit = PydanticUnit(
            payload=payload,
            provenance=["core:issue_session_token"],
        )
        req = unit.to_protobuf(contextunit_pb2)

        resp = stub.IssueSessionToken(req, metadata=metadata, timeout=10.0)
        resp_dict = MessageToDict(resp.payload)
        session_token = resp_dict.get("session_token", "")
        kid = resp_dict.get("kid", "")
        expires_at = resp_dict.get("expires_at", 0.0)
        if not session_token or not kid or not expires_at:
            error_response = resp_dict.get("error")
            error_message = resp_dict.get("message")
            if error_response:
                raise SecurityError(
                    message=f"Shield denied IssueSessionToken: [{error_response}] {error_message}",
                    code="SHIELD_DENIED_ERROR",
                )

            raise SecurityError(
                message=f"Shield returned incomplete IssueSessionToken response for project '{project_id}'",
                code="SHIELD_INVALID_RESPONSE",
            )
        return session_token, kid, expires_at
    except Exception as e:
        import grpc

        if isinstance(e, grpc.RpcError):
            status_code = getattr(e, "code", lambda: None)()
            code_name = (
                status_code.name if status_code is not None and hasattr(status_code, "name") else str(status_code)
            )
            details = getattr(e, "details", lambda: "")() or ""

            # Strip verbose gRPC internals (ip addresses, nested error chains)
            if "failed to connect" in details.lower():
                short_details = f"cannot reach Shield at {shield_url}"
            elif ";" in details:
                short_details = details.split(";")[0].strip()
            else:
                short_details = details

            raise SecurityError(
                message=f"Shield RPC [{code_name}]: {short_details}",
                code="SHIELD_RPC_ERROR",
            ) from e
        raise
    finally:
        channel.close()


# =========================================
# Factory — global singleton
# =========================================

# The active backend is set once during bootstrap (from manifest project_id
# + CU_PROJECT_SECRET) and reused by all SDK clients.
_active_backend: AuthBackend | None = None


def set_signing_backend(backend: AuthBackend) -> None:
    """Set the global active signing backend.

    Args:
        backend: The AuthBackend instance to register globally.
    """
    global _active_backend
    _active_backend = backend
    logger.info(
        "Signing backend set: %s (project=%s)",
        type(backend).__name__,
        getattr(backend, "project_id", "?"),
    )


def get_signing_backend(
    project_id: str | None = None,
    project_secret: str | None = None,
    shield_url: str | None = None,
    *,
    shield_enabled: bool = False,
) -> AuthBackend:
    """Get the signing backend for token operations.

    Resolution order:
    1. Return cached _active_backend (set by bootstrap / set_signing_backend)
    2. If explicit project_id + project_secret provided → create new backend
    3. Fallback: CU_PROJECT_SECRET env var (for service-side interceptors
       and dev environments without full bootstrap)

    Enterprise mode (Shield Session Tokens) is activated ONLY when
    ``shield_enabled=True`` — this flag comes from the project manifest
    (``services.shield.enabled``). Having ``CU_SHIELD_GRPC_URL`` in the
    environment is just a connection detail and does NOT activate Enterprise.

    Args:
        project_id: Explicit project identifier (from manifest).
        project_secret: Explicit HMAC secret. Falls back to CU_PROJECT_SECRET env var.
        shield_url: Shield gRPC URL. Falls back to CU_SHIELD_GRPC_URL env var.
        shield_enabled: Whether Enterprise/Shield mode is requested (from manifest).

    Returns:
        AuthBackend instance.

    Raises:
        ConfigurationError: If `project_id` or `project_secret` is not provided and cannot
            be resolved from configuration, or if Shield is enabled but `shield_url` is missing.
        SecurityError: If Shield mode is requested but the session token request fails.
    """
    # 1. Return cached backend if available and no explicit args
    if _active_backend is not None and project_id is None:
        return _active_backend

    if project_secret is None or shield_url is None:
        from contextunity.core.config import get_core_config

        config = get_core_config()
        if project_secret is None:
            project_secret = config.security.project_secret
        if shield_url is None:
            shield_url = config.shield_url

    if not project_id:
        raise ConfigurationError(
            message="No signing backend configured. Either:\n  1. Call set_signing_backend() during bootstrap, or\n  2. Pass project_id= and set CU_PROJECT_SECRET env var.",
            code="CONFIGURATION_ERROR",
        )
    if not project_secret:
        raise ConfigurationError(
            message="CU_PROJECT_SECRET is required. Set it via env var or pass project_secret= to get_signing_backend().",
            code="CONFIGURATION_ERROR",
        )

    # 2. Enterprise Mode — ONLY when manifest says shield: enabled
    if shield_enabled:
        if not shield_url:
            raise ConfigurationError(
                message="Shield is enabled in manifest but CU_SHIELD_GRPC_URL is not set.",
                code="MISSING_SHIELD_URL",
            )
        hmac_backend = HmacBackend(project_id, project_secret)

        # Derive required_services from cached manifest for auto-provisioning
        from contextunity.core.sdk.identity import get_required_services

        required_services = get_required_services()

        token, kid, expires_at = _request_session_token(
            project_id, shield_url, hmac_backend, required_services=required_services
        )
        backend = SessionTokenBackend(
            project_id=project_id,
            session_token=token,
            kid=kid,
            expires_at=expires_at,
            shield_url=shield_url,
            hmac_backend=hmac_backend,
        )
    else:
        # 3. Open Source Mode (Local HMAC Signing)
        backend = HmacBackend(project_id=project_id, project_secret=project_secret)

    # Cache for future calls
    set_signing_backend(backend)
    return backend


def reset_signing_backend() -> None:
    """Reset the global backend (for testing only)."""
    global _active_backend
    _active_backend = None


__all__ = [
    "SignedPayload",
    "AuthBackend",
    "SessionTokenBackend",
    "HmacBackend",
    "get_signing_backend",
    "set_signing_backend",
    "reset_signing_backend",
]
