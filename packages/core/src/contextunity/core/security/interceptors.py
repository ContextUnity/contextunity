"""gRPC interceptors for ContextUnity service-level authentication.

Provides:
- ``check_permission`` — standalone permission + tenant check.
- ``ServicePermissionInterceptor`` — unified, parameterised server interceptor.
- ``_extract_rpc_name``, ``_should_skip`` — helper utilities.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Awaitable, Callable

if TYPE_CHECKING:
    from contextunity.core.signing import AuthBackend

import grpc
from contextunity.core.logging import get_contextunit_logger

from ..tokens import ContextToken

logger = get_contextunit_logger(__name__)


# Method prefixes that bypass permission checks
_SKIP_PREFIXES = (
    "grpc.health.v1",
    "grpc.reflection.v1",
)


# ── Helpers ──────────────────────────────────────────────────────


def _extract_rpc_name(full_method: str) -> str:
    """Extract RPC name from fully-qualified method string.

    ``/brain.BrainService/Search`` → ``Search``
    """
    return full_method.rsplit("/", 1)[-1] if "/" in full_method else full_method


def _should_skip(method: str) -> bool:
    """Check if this method should skip permission checks."""
    return any(prefix in method for prefix in _SKIP_PREFIXES)


# ── Permission check ────────────────────────────────────────────


def check_permission(
    token: ContextToken,
    required: str,
    *,
    tenant_id: str | None = None,
) -> str | None:
    """Check if token has the required permission and tenant access.

    Uses ``token.has_permission()`` which is inheritance-aware
    (``admin:all`` implies ``brain:read``, etc.).

    Args:
        token: The caller's ContextToken.
        required: The exact permission string needed (e.g. ``brain:read``).
        tenant_id: If provided, also checks tenant isolation.

    Returns:
        None if allowed, or a human-readable denial reason.
    """
    if not token.has_permission(required):
        return f"missing permission: {required}"

    if tenant_id and hasattr(token, "can_access_tenant"):
        if not token.can_access_tenant(tenant_id):
            return f"tenant access denied: {tenant_id}"

    return None


# ── Unified Interceptor ─────────────────────────────────────────


class ServicePermissionInterceptor(grpc.aio.ServerInterceptor):
    """Unified gRPC server interceptor for domain-specific permission enforcement.

    Sits before all handlers and:
    1. Logs caller identity
    2. Extracts ContextToken string from gRPC metadata
    3. Infers project_id from composite kid
    4. Dynamically builds the verification backend (from Redis/Shield)
    5. Validates the token cryptographically
    6. Checks permissions
    7. Aborts with ``UNAUTHENTICATED`` / ``PERMISSION_DENIED`` if any check fails
    """

    def __init__(
        self,
        rpc_permission_map: dict[str, str],
        *,
        service_name: str = "Service",
        shield_url: str | None = None,
    ) -> None:
        self._rpc_map = rpc_permission_map
        self._service_name = service_name
        self._shield_url = shield_url
        logger.info("%s interceptor initialized (enforce mode, shield_url=%s)", self._service_name, self._shield_url)

    async def _is_token_revoked(self, token: ContextToken) -> bool:
        """Check token revocation against the shared Redis revocation store.

        **Fail-closed semantics.** When the token declares a
        ``revocation_id``, the revocation store *must* be reachable. Any
        failure — Redis not configured, client library missing,
        connection refused, timeout, or transport error — causes the
        token to be treated as revoked. This trades availability for
        security: during a Redis outage the service denies requests with
        revocable tokens rather than silently honouring them.

        Tokens without ``revocation_id`` are non-revocable by design and
        always pass this check.
        """
        if not token.revocation_id:
            return False

        import asyncio

        from ..config import get_core_config

        redis_url = get_core_config().redis_url
        if not redis_url:
            logger.error(
                "%s: token '%s' has revocation_id=%s but redis_url is not "
                "configured; failing closed (treating as revoked). Configure "
                "redis_url in the shared core config to enable revocation.",
                self._service_name,
                token.token_id,
                token.revocation_id,
            )
            return True

        try:
            import redis.asyncio as aioredis
        except ImportError:
            logger.error(
                "%s: redis[async] is not installed; cannot enforce revocation "
                "for token '%s' (revocation_id=%s); failing closed. Install "
                "with: pip install 'redis[async]'",
                self._service_name,
                token.token_id,
                token.revocation_id,
            )
            return True

        client = aioredis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        try:
            key = f"contextunity:revoked:{token.revocation_id}"
            exists = await asyncio.wait_for(client.exists(key), timeout=3.0)
            return exists > 0
        except (asyncio.TimeoutError, asyncio.CancelledError):
            logger.error(
                "%s: revocation check timed out for token '%s' "
                "(revocation_id=%s); failing closed (treating as revoked)",
                self._service_name,
                token.token_id,
                token.revocation_id,
            )
            return True
        except Exception as exc:
            logger.error(
                "%s: revocation check failed for token '%s' "
                "(revocation_id=%s): %s; failing closed (treating as revoked)",
                self._service_name,
                token.token_id,
                token.revocation_id,
                exc,
            )
            return True
        finally:
            try:
                await client.aclose()
            except Exception:
                pass

    async def _build_verifier_backend(self, token_str: str) -> "AuthBackend | None":
        """Parse the kid and build the appropriate verifier backend.

        Loads project_secret or public key from Redis via discovery.py.
        If kid points to a Shield session token and we don't have it,
        fetches it from Shield.
        """
        parts = token_str.rsplit(".", 2)
        if len(parts) != 3:
            return None

        kid = parts[0]
        if ":" not in kid:
            logger.warning("Rejecting token with legacy non-composite kid: %s", kid)
            return None

        project_id, key_version = kid.split(":", 1)

        # We need to fetch the key material from Redis
        try:
            import asyncio

            from ..discovery import get_project_key

            if asyncio.iscoroutinefunction(get_project_key):
                key_data = await get_project_key(project_id)
            else:
                key_data = get_project_key(project_id)
        except (ImportError, AttributeError):
            key_data = None

        if not key_data:
            if "session" in key_version and self._shield_url:
                try:
                    from ..discovery import update_project_public_key
                    from ..token_utils import fetch_project_public_key_async

                    pub_key_b64, returned_kid = await fetch_project_public_key_async(
                        project_id,
                        kid,
                        self._shield_url,
                        provenance=f"{self._service_name.lower()}:fetch_public_key",
                    )
                    update_project_public_key(project_id, pub_key_b64, returned_kid)
                    try:
                        from contextunity.core.ed25519 import Ed25519Backend

                        return Ed25519Backend(public_key_b64=pub_key_b64, kid=returned_kid)
                    except ImportError:
                        logger.error("contextunity.shield not installed, cannot verify Ed25519 tokens")
                        return None
                except Exception as e:
                    logger.warning(
                        "Failed bootstrap public-key fetch from Shield for %s: %s",
                        kid,
                        e,
                    )
                    return None
            # Fallback: CU_PROJECT_SECRET env var (dev/testing, or single-project setup)

            from ..config import get_core_config

            secret = get_core_config().security.project_secret
            if secret:
                from ..signing import HmacBackend

                return HmacBackend(project_id, project_secret=secret)
            logger.warning("No key material found in Redis for project %s", project_id)
            return None

        # Determine Algorithm
        if "session" in key_version:
            # Ed25519 Session Token
            pub_key_b64 = key_data.get("public_key_b64")
            if not pub_key_b64 and self._shield_url:
                try:
                    from ..discovery import update_project_public_key
                    from ..token_utils import fetch_project_public_key_async

                    pub_key_b64, returned_kid = await fetch_project_public_key_async(
                        project_id,
                        kid,
                        self._shield_url,
                        provenance=f"{self._service_name.lower()}:fetch_public_key",
                    )
                    update_project_public_key(project_id, pub_key_b64, returned_kid)
                except Exception as e:
                    logger.warning("Failed to fetch public key from Shield for %s: %s", kid, e)
                    return None

            if pub_key_b64:
                try:
                    from contextunity.core.ed25519 import Ed25519Backend

                    return Ed25519Backend(public_key_b64=pub_key_b64, kid=kid)
                except ImportError:
                    logger.error("contextunity.shield not installed, cannot verify Ed25519 tokens")
        else:
            # HMAC Token
            secret = key_data.get("project_secret")
            if not secret:
                logger.warning(
                    "No HMAC secret found for project %s (kid=%s, key_version=%s)", project_id, kid, key_version
                )
                return None

            from ..signing import HmacBackend

            return HmacBackend(project_id, project_secret=secret)

    async def intercept_service(
        self,
        continuation: Callable[[grpc.HandlerCallDetails], Awaitable[grpc.RpcMethodHandler]],
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler:
        """Intercept incoming gRPC calls for permission validation.

        Dual-header flow (Enterprise mode with SessionTokenBackend):
          - ``authorization``: Ed25519 SessionToken → project-level authn + permission check
          - ``x-context-token``: HMAC ContextToken → per-request user identity

        Single-header flow (HMAC mode):
          - ``authorization``: HMAC ContextToken → both authn and user identity
        """
        method = handler_call_details.method or ""

        # Skip health checks / reflection
        if _should_skip(method):
            return await continuation(handler_call_details)

        rpc_name = _extract_rpc_name(method)
        metadata = dict(handler_call_details.invocation_metadata or [])

        # ── Extract token strings ─────────────────────────────────
        # Primary: authorization header (project auth / single-header)
        auth_token_str = ""
        auth = metadata.get("authorization", "")
        if auth.startswith("Bearer "):
            auth_token_str = auth[7:].strip()

        # Secondary: x-context-token (user identity in dual-header mode)
        user_token_str = metadata.get("x-context-token", "").strip()

        # Pick the primary token string for auth/permission verification
        token_str = auth_token_str or user_token_str

        # Build Verifier Backend & Verify Token
        token: ContextToken | None = None
        caller_id = "anonymous"
        tenant_info = ""

        if token_str:
            from ..token_utils import parse_token_string, verify_token_string

            # For logging only: parse without verification
            unsafe_token = parse_token_string(token_str)
            if unsafe_token:
                caller_id = unsafe_token.agent_id or unsafe_token.token_id or "unknown"
                if unsafe_token.allowed_tenants:
                    tenant_info = f" tenants={list(unsafe_token.allowed_tenants)}"

            logger.info(
                "%s RPC %s | caller=%s%s",
                self._service_name,
                rpc_name,
                caller_id,
                tenant_info,
            )

            backend = await self._build_verifier_backend(token_str)
            if backend:
                token = verify_token_string(token_str, backend)

                # ── Key-refresh retry for session tokens ──────────
                # If verification failed, the cached public key in Redis
                # may be stale (e.g. Shield was restarted with a new keypair).
                # Fetch a fresh key from Shield and retry exactly once.
                if token is None and self._shield_url:
                    parts = token_str.rsplit(".", 2)
                    if len(parts) == 3:
                        kid = parts[0]
                        if ":" in kid:
                            _proj_id, key_ver = kid.split(":", 1)
                            if "session" in key_ver:
                                try:
                                    from ..discovery import update_project_public_key
                                    from ..token_utils import fetch_project_public_key_async

                                    pub_b64, ret_kid = await fetch_project_public_key_async(
                                        _proj_id,
                                        kid,
                                        self._shield_url,
                                        provenance=f"{self._service_name.lower()}:key_refresh_retry",
                                    )
                                    update_project_public_key(_proj_id, pub_b64, ret_kid)

                                    from contextunity.core.ed25519 import Ed25519Backend as _Ed

                                    fresh_backend = _Ed(public_key_b64=pub_b64, kid=ret_kid)
                                    token = verify_token_string(token_str, fresh_backend)
                                    if token:
                                        logger.info(
                                            "%s key-refresh retry succeeded for %s (stale Redis cache)",
                                            self._service_name,
                                            kid,
                                        )
                                except Exception as retry_exc:
                                    logger.debug(
                                        "%s key-refresh retry failed for %s: %s",
                                        self._service_name,
                                        kid,
                                        retry_exc,
                                    )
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
        elif token.is_expired():
            deny_reason = f"token expired (token '{token.token_id}')"
            deny_code = grpc.StatusCode.UNAUTHENTICATED
        elif await self._is_token_revoked(token):
            deny_reason = f"token revoked (token '{token.token_id}')"
            deny_code = grpc.StatusCode.UNAUTHENTICATED
        elif required_permission:
            # Non-empty permission string — enforce it.
            # Empty string ("") means identity-only: the RPC handler manages
            # its own authorization (e.g. RegisterManifest).
            perm_denial = check_permission(token, required_permission)
            if perm_denial:
                deny_reason = f"{perm_denial} (token '{token.token_id}')"
                deny_code = grpc.StatusCode.PERMISSION_DENIED

        if deny_reason:
            # ── ENFORCE mode: actually block ──────────────────────
            logger.warning(
                "%s DENIED '%s' — %s",
                self._service_name,
                rpc_name,
                deny_reason,
            )

            _deny_msg = f"{self._service_name}: {rpc_name} denied — {deny_reason}"
            _deny_status = deny_code

            async def _denied_unary_unary(request, context):
                await context.abort(_deny_status, _deny_msg)

            async def _denied_unary_stream(request, context):
                await context.abort(_deny_status, _deny_msg)
                yield

            async def _denied_stream_unary(request_iterator, context):
                await context.abort(_deny_status, _deny_msg)

            async def _denied_stream_stream(request_iterator, context):
                await context.abort(_deny_status, _deny_msg)
                yield

            handler = await continuation(handler_call_details)
            if not handler:
                return grpc.unary_unary_rpc_method_handler(_denied_unary_unary)

            req_stream = getattr(handler, "request_streaming", False)
            res_stream = getattr(handler, "response_streaming", False)

            if req_stream and res_stream:
                return grpc.stream_stream_rpc_method_handler(_denied_stream_stream)
            elif req_stream:
                return grpc.stream_unary_rpc_method_handler(_denied_stream_unary)
            elif res_stream:
                return grpc.unary_stream_rpc_method_handler(_denied_unary_stream)
            else:
                return grpc.unary_unary_rpc_method_handler(_denied_unary_unary)

        logger.debug(
            "%s ALLOWED '%s' for token '%s'",
            self._service_name,
            rpc_name,
            token.token_id if token else "anonymous",
        )

        # ── User identity enrichment from x-context-token ─────────
        # Two distinct modes — no mixing:
        #   Enterprise (Ed25519 session token): transport already authenticated,
        #     parse x-context-token for user_id without HMAC (Router doesn't
        #     have project HMAC key — by design).
        #   Open-Source (HMAC): verify x-context-token cryptographically.
        user_identity_token: ContextToken | None = None
        if token is not None and user_token_str and auth_token_str and user_token_str != auth_token_str:
            user_id_from_auth = getattr(token, "user_id", None)
            if not user_id_from_auth or user_id_from_auth == "system":
                # Detect mode from primary auth kid
                primary_is_enterprise = False
                parts = auth_token_str.rsplit(".", 2)
                if len(parts) == 3 and ":" in parts[0]:
                    _, key_ver = parts[0].split(":", 1)
                    primary_is_enterprise = "session" in key_ver

                if primary_is_enterprise:
                    # Enterprise: session token proves caller identity.
                    # x-context-token carries user_id under authenticated transport.
                    parsed = parse_token_string(user_token_str)
                    if parsed and parsed.user_id:
                        user_identity_token = parsed
                        logger.debug(
                            "%s: user identity from x-context-token (enterprise): user_id=%s",
                            self._service_name,
                            parsed.user_id,
                        )
                else:
                    # Open-Source: HMAC verification required.

                    user_backend = await self._build_verifier_backend(user_token_str)
                    if user_backend:
                        try:
                            user_identity_token = verify_token_string(user_token_str, user_backend)
                            if user_identity_token and user_identity_token.user_id:
                                logger.debug(
                                    "%s: user identity from verified x-context-token: user_id=%s",
                                    self._service_name,
                                    user_identity_token.user_id,
                                )
                        except Exception as e:
                            logger.warning(
                                "%s: failed to verify x-context-token: %s",
                                self._service_name,
                                e,
                            )
                    else:
                        logger.warning(
                            "%s: ignoring x-context-token — no verifier backend available",
                            self._service_name,
                        )

        # ── Set verified auth context for downstream handlers ─────
        if token is not None and token_str:
            from ..authz.context import VerifiedAuthContext, set_auth_context

            # Extract project_id from kid
            project_id = None
            parts = token_str.rsplit(".", 2)
            if len(parts) == 3 and ":" in parts[0]:
                project_id = parts[0].split(":", 1)[0]

            # If we have a user identity token, enrich the auth context
            # with user_id (verified via HMAC or parsed under Enterprise session)
            effective_token = token
            if user_identity_token and user_identity_token.user_id:
                import dataclasses

                effective_token = dataclasses.replace(
                    token,
                    user_id=user_identity_token.user_id,
                    user_namespace=user_identity_token.user_namespace,
                )

            auth_ctx = VerifiedAuthContext.from_token(
                effective_token,
                token_str,
                project_id=project_id,
            )
            set_auth_context(auth_ctx)

        return await continuation(handler_call_details)


__all__ = [
    "ServicePermissionInterceptor",
    "_extract_rpc_name",
    "_should_skip",
    "check_permission",
]
