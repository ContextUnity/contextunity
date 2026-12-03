"""gRPC interceptors for ContextUnity service-level authentication.
Provides:
- ``check_permission`` — standalone permission + tenant check.
- ``ServicePermissionInterceptor`` — unified, parameterised server interceptor.
- ``_extract_rpc_name``, ``_should_skip`` — helper utilities.
Backend resolution (HMAC / Ed25519 / Shield key fetch) and token
revocation are delegated to ``backend_resolver``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import TYPE_CHECKING, TypeVar, override

import grpc
from contextunity.core.grpc_metadata import invocation_metadata_as_dict
from contextunity.core.logging import get_contextunit_logger

from ..tokens import ContextToken
from .interceptor_request_policy import (
    build_denial_handler,
    check_permission,
    extract_rpc_name,
    mask_token_id,
    should_skip,
)

if TYPE_CHECKING:
    from ..auth_posture import AuthRuntimePosture
    from ..config import SharedConfig

logger = get_contextunit_logger(__name__)

_RequestT = TypeVar("_RequestT")
_ResponseT = TypeVar("_ResponseT")

# Stable public re-exports retained for existing consumers.
_extract_rpc_name = extract_rpc_name
_should_skip = should_skip

# ── Unified Interceptor ─────────────────────────────────────────


class ServicePermissionInterceptor(grpc.aio.ServerInterceptor):
    """Unified gRPC server interceptor for domain-specific permission enforcement.

    Sits before all handlers and:
    1. Logs caller identity
    2. Extracts ContextToken string from gRPC metadata
    3. Uses composite kid only for bounded verifier lookup
    4. Validates the token cryptographically under the resolved posture
    5. Resolves the signed project/platform binding after verification
    6. Checks permissions
    7. Aborts with ``UNAUTHENTICATED`` / ``PERMISSION_DENIED`` if any check fails
    """

    def __init__(
        self,
        rpc_permission_map: dict[str, str],
        *,
        service_name: str = "Service",
        shield_url: str | None = None,
        config: SharedConfig | None = None,
        posture: AuthRuntimePosture | None = None,
        allow_local_platform_hmac: bool = False,
    ) -> None:
        """Initialize the unified service permission interceptor.

        Args:
            rpc_permission_map: Mapping of RPC methods to their required permission string.
            service_name: Name of the service being intercepted.
            shield_url: Optional URL to the ContextShield service for key resolution.
            config: Shared configuration used to resolve the auth posture when
                no explicit posture is supplied.
            posture: Explicit resolved authentication posture, if available.
            allow_local_platform_hmac: Explicitly admit the local platform
                operator authority on this service surface. The default is
                fail-closed; the flag has no effect outside Local-with-Shield.
        """
        self._rpc_map: dict[str, str] = rpc_permission_map
        self._service_name: str = service_name
        self._shield_url: str | None = shield_url
        self._config: SharedConfig | None = config
        if posture is None:
            from ..auth_posture import resolve_auth_runtime_posture
            from ..config import get_core_config

            resolved_config = config if config is not None else get_core_config()
            posture = resolve_auth_runtime_posture(
                local_mode=resolved_config.local_mode,
                shield_enabled=bool(shield_url),
            )
        self._posture = posture
        self._allow_local_platform_hmac = allow_local_platform_hmac
        logger.info(
            "%s interceptor initialized (enforce mode, posture=%s, shield_url=%s)",
            self._service_name,
            self._posture.value,
            self._shield_url,
        )

    async def _is_token_revoked(self, token: ContextToken) -> bool:
        """Ask the configured revocation backend whether a token is revoked.

        Args:
            token: Cryptographically verified caller token.

        Returns:
            ``True`` when the token is revoked.
        """
        from .backend_resolver import is_token_revoked

        return await is_token_revoked(
            token,
            service_name=self._service_name,
            config=self._config,
        )

    async def _build_verifier_backend(self, token_str: str):
        """Resolve a verifier under this service's authentication posture.

        Args:
            token_str: Encoded caller token used for bounded key lookup.

        Returns:
            Verifier backend, or ``None`` when no admissible backend exists.
        """
        from .backend_resolver import build_verifier_backend

        return await build_verifier_backend(
            token_str,
            shield_url=self._shield_url,
            service_name=self._service_name,
            config=self._config,
            posture=self._posture,
            allow_local_platform_hmac=self._allow_local_platform_hmac,
        )

    @override
    async def intercept_service(
        self,
        continuation: Callable[
            [grpc.HandlerCallDetails],
            Awaitable[grpc.RpcMethodHandler[_RequestT, _ResponseT] | None],
        ],
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler[_RequestT, _ResponseT] | None:
        """Authorize an RPC before resolving its handler.

        Health and reflection methods bypass authorization. Other methods
        require a mapped permission, a verified and unexpired token, a valid
        project binding, and a non-revoked token. A successful check sets the
        verified authentication context for the handler.

        Args:
            continuation: gRPC resolver for the target handler.
            handler_call_details: Incoming RPC method and metadata.

        Returns:
            Resolved handler or a denial handler. Missing or invalid tokens
            yield ``UNAUTHENTICATED``; unmapped or disallowed permissions yield
            ``PERMISSION_DENIED``.
        """
        method: str = getattr(handler_call_details, "method", "") or ""

        # Skip health checks / reflection
        if should_skip(method):
            return await continuation(handler_call_details)

        rpc_name = extract_rpc_name(method)
        raw_metadata = getattr(handler_call_details, "invocation_metadata", None)
        metadata = invocation_metadata_as_dict(raw_metadata)

        # ── Extract token strings ─────────────────────────────────
        # Primary: authorization header (project auth / single-header)
        auth_token_str: str = ""
        auth_raw = metadata.get("authorization", "")
        auth = auth_raw.decode("utf-8") if isinstance(auth_raw, bytes) else str(auth_raw)

        if auth.startswith("Bearer "):
            auth_token_str = auth[7:].strip()

        token_str: str = auth_token_str

        # Build Verifier Backend & Verify Token
        token: ContextToken | None = None
        binding_error: str | None = None
        if token_str:
            from ..token_utils import verify_token_string

            logger.info(
                "%s RPC %s | caller=unverified",
                self._service_name,
                rpc_name,
            )

            backend = await self._build_verifier_backend(token_str)
            if backend:
                # Expiry is enforced below with a distinct "token expired" denial.
                token = verify_token_string(token_str, backend, allow_expired=True)

                # ── Key-refresh retry for session tokens ──────────
                # If verification failed, the cached public key in Redis
                # may be stale (e.g. Shield was restarted with a new keypair).
                # Fetch a fresh key from Shield and retry exactly once.
                if token is None and self._shield_url:
                    token = await self._retry_with_fresh_key(token_str)

                if token is not None:
                    caller_id = token.agent_id or token.token_id or "unknown"
                    tenant_info = f" tenants={list(token.allowed_tenants)}" if token.allowed_tenants else ""
                    logger.info(
                        "%s RPC %s | caller=%s%s",
                        self._service_name,
                        rpc_name,
                        caller_id,
                        tenant_info,
                    )
                    parts = token_str.rsplit(".", 2)
                    kid = parts[0] if len(parts) == 3 else ""
                    verifier_project_id, _, key_version = kid.partition(":")
                    from ..auth_posture import (
                        LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
                        VerifierAuthority,
                        resolve_verified_project_binding,
                    )

                    authority = (
                        VerifierAuthority.SHIELD_PROJECT
                        if "session" in key_version
                        else VerifierAuthority.PLATFORM_HMAC
                    )
                    try:
                        resolved_binding = resolve_verified_project_binding(
                            token,
                            authority=authority,
                            verifier_project_id=verifier_project_id,
                            allow_legacy_project=LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
                        )
                        token = replace(token, project_binding=resolved_binding)
                    except PermissionError as exc:
                        binding_error = str(exc)
        else:
            logger.info(
                "%s RPC %s | caller=anonymous",
                self._service_name,
                rpc_name,
            )

        # ── SECURITY ──────────────────────────────────────────────

        # Map RPC to required permission
        required_permission = self._rpc_map.get(rpc_name)
        deny_reason: str | None = None
        deny_code: grpc.StatusCode = grpc.StatusCode.PERMISSION_DENIED

        if required_permission is None:
            deny_reason = "RPC not mapped to permission"
            deny_code = grpc.StatusCode.PERMISSION_DENIED
        elif not token_str:
            deny_reason = f"no token (requires {required_permission or 'identity'})"
            deny_code = grpc.StatusCode.UNAUTHENTICATED
        elif token is None:
            deny_reason = "invalid token (cryptographic verification failed)"
            deny_code = grpc.StatusCode.UNAUTHENTICATED
        elif binding_error is not None:
            deny_reason = f"invalid token binding ({binding_error})"
            deny_code = grpc.StatusCode.UNAUTHENTICATED
        elif token.is_expired():
            deny_reason = f"token expired (token '{mask_token_id(token.token_id)}')"
            deny_code = grpc.StatusCode.UNAUTHENTICATED
        elif await self._is_token_revoked(token):
            deny_reason = f"token revoked (token '{mask_token_id(token.token_id)}')"
            deny_code = grpc.StatusCode.UNAUTHENTICATED
        elif required_permission:
            # Non-empty permission string — enforce it.
            # Empty string ("") means identity-only: the RPC handler manages
            # its own authorization (e.g. RegisterManifest).
            perm_denial = check_permission(token, required_permission)
            if perm_denial:
                deny_reason = f"{perm_denial} (token '{mask_token_id(token.token_id)}')"
                deny_code = grpc.StatusCode.PERMISSION_DENIED

        if deny_reason:
            from ..authz.context import reset_auth_context

            reset_auth_context()
            return await build_denial_handler(
                logger=logger,
                service_name=self._service_name,
                rpc_name=rpc_name,
                deny_reason=deny_reason,
                deny_code=deny_code,
                continuation=continuation,
                handler_call_details=handler_call_details,
            )

        logger.debug(
            "%s ALLOWED '%s' for token '%s'",
            self._service_name,
            rpc_name,
            mask_token_id(token.token_id) if token else "anonymous",
        )

        # ── Set verified auth context for downstream handlers ─────
        if token is not None and token_str:
            from ..authz.context import VerifiedAuthContext, set_auth_context

            auth_ctx = VerifiedAuthContext.from_token(
                token,
                token_str,
                project_binding=token.project_binding,
            )
            set_auth_context(auth_ctx)

        return await continuation(handler_call_details)

    async def _retry_with_fresh_key(self, token_str: str) -> ContextToken | None:
        """Re-fetch Ed25519 key from Shield and retry verification once.

        Pre-verification retry diagnostics use only a fixed failure
        classification and never expose unverified token components.

        Args:
            token_str: Encoded session token to verify with a fresh Shield key.

        Returns:
            Verified token after a successful refresh, or ``None`` when the
            token is ineligible, the fetch fails, or verification fails.
        """
        from ..token_utils import verify_token_string

        if not self._shield_url:
            return None

        parts = token_str.rsplit(".", 2)
        if len(parts) != 3:
            return None

        kid = parts[0]
        if ":" not in kid:
            return None

        _proj_id, key_ver = kid.split(":", 1)
        if "session" not in key_ver:
            return None

        try:
            from ..token_utils import fetch_project_public_key_async

            pub_b64, ret_kid = await fetch_project_public_key_async(
                _proj_id,
                kid,
                self._shield_url,
                provenance=f"{self._service_name.lower()}:key_refresh_retry",
                config=self._config,
            )

            from contextunity.core.ed25519 import Ed25519Backend as _Ed

            fresh_backend = _Ed(public_key_b64=pub_b64, kid=ret_kid)
            token = verify_token_string(token_str, fresh_backend, allow_expired=True)
            if token:
                from .backend_resolver import cache_session_verifier

                cache_session_verifier(
                    shield_url=self._shield_url,
                    kid=ret_kid,
                    backend=fresh_backend,
                )
                logger.info(
                    "%s key-refresh retry succeeded for %s",
                    self._service_name,
                    kid,
                )
            return token
        except Exception:
            logger.debug("%s session key-refresh retry failed", self._service_name)
            return None


__all__ = [
    "ServicePermissionInterceptor",
    "_extract_rpc_name",
    "_should_skip",
    "check_permission",
    "mask_token_id",
]
