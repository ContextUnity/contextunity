"""Verifier backend resolution for ContextToken authentication.

Resolves the correct signing backend (HMAC or Ed25519) given a raw token
string.  Also provides token revocation checking against the Redis
revocation store.

Extracted from ``interceptors.py`` to keep the interceptor focused on
gRPC control flow while this module owns the "where does the key live?"
decision tree.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Awaitable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..auth_posture import AuthRuntimePosture
    from ..config import SharedConfig
    from ..signing import VerifierBackend

from contextunity.core.logging import get_contextunit_logger

from ..engram_service_binding import is_finite_timestamp
from ..token_utils.identity import TokenKind, is_session_token, parse_legacy_session_project_id
from ..tokens import ContextToken, ProjectBound

logger = get_contextunit_logger(__name__)

# Must match contextunity.shield.revocation.EPOCH_KEY_PREFIX. Duplicated here
# (rather than imported) because core cannot depend on the shield package —
# the same pattern already used for the "contextunity:revoked:" prefix below.
_EPOCH_KEY_PREFIX = "contextunity:epoch"
_MAX_SESSION_VERIFIERS = 256
_session_verifiers: OrderedDict[tuple[str, str], VerifierBackend] = OrderedDict()


def cache_session_verifier(*, shield_url: str, kid: str, backend: VerifierBackend) -> None:
    """Cache one immutable, versioned Ed25519 verifier with a bounded LRU."""
    key = (shield_url, kid)
    _session_verifiers[key] = backend
    _session_verifiers.move_to_end(key)
    while len(_session_verifiers) > _MAX_SESSION_VERIFIERS:
        _session_verifiers.popitem(last=False)


def reset_session_verifier_cache() -> None:
    """Clear verifier state for tests and explicit runtime reconfiguration."""
    _session_verifiers.clear()


def _session_epoch_scope(token: ContextToken) -> tuple[str, float] | None:
    """Return the ``(project_id, iat)`` to compare with the project epoch.

    A signed ``session`` kind takes the project from ``ProjectBound``. Kind-less
    legacy ``session:`` IDs take it from the ID and are skipped without ``iat``.

    Raises:
        PermissionError: The session claims cannot be checked against an epoch.
    """
    if not is_session_token(token.token_id, token.token_kind):
        return None
    binding = token.project_binding
    bound_project = binding.project_id if isinstance(binding, ProjectBound) else None
    if token.token_kind is TokenKind.SESSION:
        project_id = bound_project
    else:
        project_id = parse_legacy_session_project_id(token.token_id)
        if project_id is None:
            return None
        if bound_project not in (None, project_id):
            raise PermissionError("Signed project binding conflicts with the legacy session ID")
        if token.iat is None:
            return None
    if project_id is None or not is_finite_timestamp(token.iat):
        raise PermissionError("Session token lacks a project binding or finite issue time")
    return project_id, token.iat


async def is_token_revoked(
    token: ContextToken,
    *,
    service_name: str = "Service",
    config: SharedConfig | None = None,
) -> bool:
    """Check token revocation against the shared Redis revocation store.

    Two independent checks use the same Redis client session:

    1. **Explicit revocation** — ``revocation_id`` denylist entry
       (``contextunity:revoked:{revocation_id}``).
    2. **Project epoch (revoke-all)** — session tokens are revoked if
       ``token.iat`` predates the project's ``contextunity:epoch:{project_id}``
       watermark. A signed ``session`` kind without ``ProjectBound`` or a finite
       ``iat`` is revoked outright.

    Outside local mode, a missing Redis configuration or failed revocation
    check treats the token as revoked. In local mode, a missing Redis URL skips
    both checks; connection and transport failures still treat it as revoked.

    Tokens with neither a ``revocation_id`` nor a session epoch scope pass
    without contacting Redis.

    Args:
        token: Token whose revocation ID and session epoch are checked.
        service_name: Service label used in diagnostic logs.
        config: Shared runtime configuration; the active singleton is used
            when omitted.

    Returns:
        ``True`` when the token is revoked or a required check fails closed.
    """
    try:
        epoch_scope = _session_epoch_scope(token)
    except PermissionError as exc:
        logger.error("%s: token '%s' rejected: %s; treating as revoked", service_name, token.token_id, exc)
        return True

    if not token.revocation_id and epoch_scope is None:
        return False

    if config is None:
        from ..config import get_core_config

        config = get_core_config()

    redis_url = config.redis.url if config.redis.enabled else ""
    if not redis_url:
        if config.local_mode:
            logger.debug(
                "%s: skipping revocation check for token '%s' in local_mode (no redis)",
                service_name,
                token.token_id,
            )
            return False
        logger.error(
            (
                "%s: token '%s' requires a revocation check (revocation_id=%s, "
                "session_epoch_check=%s) but redis_url is not configured; failing "
                "closed (treating as revoked). Configure redis_url in the shared "
                "core config to enable revocation."
            ),
            service_name,
            token.token_id,
            token.revocation_id,
            epoch_scope is not None,
        )
        return True

    return await _is_revoked_in_redis(redis_url, token, epoch_scope, service_name)


async def _is_revoked_in_redis(
    redis_url: str,
    token: ContextToken,
    epoch_scope: tuple[str, float] | None,
    service_name: str,
) -> bool:
    """Query the denylist and project epoch; every client failure means revoked."""
    import asyncio

    try:
        import redis.asyncio as aioredis
    except ImportError:
        logger.error(
            (
                "%s: redis[async] is not installed; cannot enforce revocation "
                "for token '%s'; failing closed. Install with: pip install 'redis[async]'"
            ),
            service_name,
            token.token_id,
        )
        return True

    try:
        client = aioredis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
    except Exception as exc:
        logger.error(
            "%s: revocation client construction failed for token '%s': %s; failing closed (treating as revoked)",
            service_name,
            token.token_id,
            exc,
        )
        return True
    try:
        if token.revocation_id:
            key = f"contextunity:revoked:{token.revocation_id}"
            exists_awaitable: Awaitable[object] = client.exists(key)
            exists_count_raw: object = await asyncio.wait_for(exists_awaitable, timeout=3.0)
            exists_count = int(exists_count_raw) if isinstance(exists_count_raw, int) else 0
            if exists_count > 0:
                return True

        if epoch_scope is not None:
            project_id, issued_at = epoch_scope
            epoch_awaitable: Awaitable[object] = client.get(f"{_EPOCH_KEY_PREFIX}:{project_id}")
            epoch_raw: object = await asyncio.wait_for(epoch_awaitable, timeout=3.0)
            if epoch_raw is not None:
                return _predates_epoch(issued_at, epoch_raw, project_id, token.token_id, service_name)

        return False
    except (TimeoutError, asyncio.CancelledError):
        logger.error(
            "%s: revocation check timed out for token '%s'; failing closed (treating as revoked)",
            service_name,
            token.token_id,
        )
        return True
    except Exception as exc:
        logger.error(
            "%s: revocation check failed for token '%s': %s; failing closed (treating as revoked)",
            service_name,
            token.token_id,
            exc,
        )
        return True
    finally:
        try:
            close_awaitable: Awaitable[object] = client.aclose()
            _ = await close_awaitable
        except Exception:
            pass


def _predates_epoch(issued_at: float, epoch_raw: object, project_id: str, token_id: str, service_name: str) -> bool:
    """Compare ``iat`` with the stored epoch; an unreadable epoch means revoked."""
    try:
        epoch_ts = float(str(epoch_raw))
    except (TypeError, ValueError):
        return True
    if not math.isfinite(epoch_ts):
        return True
    if issued_at >= epoch_ts:
        return False
    logger.warning(
        "%s: token '%s' issued before project '%s' epoch bump (issued_at=%.3f < epoch=%.3f); treating as revoked",
        service_name,
        token_id,
        project_id,
        issued_at,
        epoch_ts,
    )
    return True


async def build_verifier_backend(
    token_str: str,
    *,
    shield_url: str | None = None,
    service_name: str = "Service",
    config: SharedConfig | None = None,
    posture: AuthRuntimePosture | None = None,
    allow_local_platform_hmac: bool = False,
) -> VerifierBackend | None:
    """Parse the kid and build the appropriate verifier backend.

    Session tokens resolve Ed25519 public keys from Shield. HMAC tokens use the
    posture-resolved ``CU_PLATFORM_SECRET`` trust root.

    Resolution order:
      1. Resolve the trusted runtime posture (or consume the supplied result)
      2. Admit exactly one candidate authority for the token family
      3. Build the bounded verifier selected by ``kid``

    Pre-verification diagnostics may report only a fixed candidate-family
    classification. They must not expose raw token or ``kid`` components.
    """
    parts = token_str.rsplit(".", 2)
    if len(parts) != 3:
        return None

    kid = parts[0]
    if ":" not in kid:
        logger.warning("Rejecting token with legacy verifier identifier")
        return None

    project_id, key_version = kid.split(":", 1)

    if config is None:
        from ..config import get_core_config

        config = get_core_config()

    if posture is None:
        from ..auth_posture import resolve_auth_runtime_posture

        posture = resolve_auth_runtime_posture(
            local_mode=config.local_mode,
            shield_enabled=bool(shield_url),
        )

    if "session" in key_version:
        if not posture.shield_enabled:
            logger.warning("Rejecting Shield session token while Shield authority is disabled")
            return None
        if not shield_url:
            logger.warning("No Shield URL configured for session verifier candidate")
            return None
        cache_key = (shield_url, kid)
        cached = _session_verifiers.get(cache_key)
        if cached is not None:
            _session_verifiers.move_to_end(cache_key)
            return cached
        return await _bootstrap_ed25519_from_shield(project_id, kid, shield_url, service_name, config=config)

    if "hmac" not in key_version:
        logger.warning("Rejecting token with unsupported verifier candidate")
        return None
    if posture.shield_enabled:
        if not (posture.is_local and allow_local_platform_hmac and project_id == "platform"):
            logger.warning("Rejecting HMAC token on Shield-backed project runtime")
            return None

    from ..auth_posture import resolve_platform_hmac_secret

    try:
        secret = resolve_platform_hmac_secret(
            posture,
            platform_secret=config.security.platform_secret,
            project_secret=config.security.project_secret,
        )
    except ValueError:
        logger.error("Auth secret configuration rejected")
        return None
    if not secret:
        logger.warning(
            "No CU_PLATFORM_SECRET found for HMAC verifier candidate",
        )
        return None

    from ..signing import HmacBackend

    return HmacBackend(project_id, project_secret=secret)


async def _bootstrap_ed25519_from_shield(
    project_id: str,
    kid: str,
    shield_url: str,
    service_name: str,
    *,
    config: SharedConfig | None = None,
) -> VerifierBackend | None:
    """Fetch Ed25519 public key from Shield when no store record exists."""
    try:
        from ..token_utils import fetch_project_public_key_async

        pub_key_b64, returned_kid = await fetch_project_public_key_async(
            project_id,
            kid,
            shield_url,
            provenance=f"{service_name.lower()}:fetch_public_key",
            config=config,
        )
        try:
            from contextunity.core.ed25519 import Ed25519Backend

            backend = Ed25519Backend(public_key_b64=pub_key_b64, kid=returned_kid)
            cache_session_verifier(shield_url=shield_url, kid=returned_kid, backend=backend)
            return backend
        except ImportError:
            logger.error("contextunity.shield not installed, cannot verify Ed25519 tokens")
            return None
    except Exception:
        logger.warning("Failed bootstrap public-key fetch from Shield")
        return None


__all__ = [
    "build_verifier_backend",
    "cache_session_verifier",
    "is_token_revoked",
    "reset_session_verifier_cache",
]
