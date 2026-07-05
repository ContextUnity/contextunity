"""contextunity.router middleware — Shield integration for the Router dispatcher.
Provides a middleware layer that checks all incoming requests through
Shield (prompt injection, jailbreak, PII detection) before processing.
Integration:
    The middleware hooks into the Router's dispatcher graph as a
    pre-LLM guard layer. Controlled by CU_SHIELD_ENABLED config.
Usage:
    from contextunity.shield.middleware import ShieldMiddleware
    middleware = ShieldMiddleware()
    result = await middleware.pre_llm_guard(user_input, context=rag_chunks)
    if result.blocked:
        return error_response(result.reason)
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger
from contextunity.shield.firewall.rag import RAGCheckResult
from contextunity.shield.firewall.shield import Shield, ShieldResult

if TYPE_CHECKING:
    from contextunity.core.tokens import ContextToken
    from contextunity.shield.firewall.pii import PIIValidator
    from contextunity.shield.firewall.rag import RAGContextValidator

logger = get_contextunit_logger(__name__)


@dataclass
class MiddlewareConfig:
    """Configuration for Shield middleware.

    Attributes:
        shield_enabled: Master toggle for Shield checks.
        pii_detection: Enable PII detection validator.
        rag_validation: Enable RAG context validation.
        fail_open: If True, allow on Shield errors (dev mode).
        log_allowed: Log allowed requests (verbose).
        request_size_limit: Max request size in characters.
    """

    shield_enabled: bool = True
    pii_detection: bool = True
    rag_validation: bool = True
    fail_open: bool = False
    log_allowed: bool = False
    request_size_limit: int = 50_000


@dataclass
class MiddlewareResult:
    """Result from middleware processing."""

    allowed: bool = True
    shield_result: ShieldResult | None = None
    rag_flagged: list[RAGCheckResult] = field(default_factory=list)
    pii_detected: bool = False
    processing_ms: float = 0.0
    reason: str = ""

    @property
    def blocked(self) -> bool:
        """Blocked.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        return not self.allowed


class ShieldMiddleware:
    _config: MiddlewareConfig
    _shield: Shield
    _pii_validator: PIIValidator | None
    _rag_validator: RAGContextValidator | None
    """Pre-LLM guard layer for contextunity.router.

    Checks:
    1. Prompt injection / jailbreak detection
    2. PII detection (optional, requires PIIValidator)
    3. RAG context validation (optional)
    4. Request size limits

    Args:
        config: Middleware configuration.
        shield: Optional pre-configured Shield instance.
    """

    def __init__(
        self,
        config: MiddlewareConfig | None = None,
        shield: Shield | None = None,
    ) -> None:
        """Initialize a new instance of ShieldMiddleware.

        Args:
            config (MiddlewareConfig | None): The configuration settings dict or object.
            shield (Shield | None): The shield parameter.
        """
        self._config = config or MiddlewareConfig()
        self._shield = shield or Shield()
        self._pii_validator = None
        self._rag_validator = None

        if self._config.pii_detection:
            try:
                from contextunity.shield.firewall.pii import PIIValidator

                self._pii_validator = PIIValidator()
            except ImportError:
                logger.debug("PIIValidator not available")

        if self._config.rag_validation:
            try:
                from contextunity.shield.firewall.rag import RAGContextValidator

                self._rag_validator = RAGContextValidator()
            except ImportError:
                logger.debug("RAGContextValidator not available")

    async def pre_llm_guard(
        self,
        user_input: str,
        *,
        context: str = "",
        rag_chunks: list[dict[str, object]] | None = None,
        request_id: str = "",
        tenant: str = "",
        token: ContextToken | None = None,
    ) -> MiddlewareResult:
        """Run all Shield checks before LLM processing.

        Args:
            user_input: The user's message.
            context: System/conversation context.
            rag_chunks: Retrieved RAG chunks (optional).
            request_id: Request tracking ID.
            tenant: Tenant identifier the request is being processed for. If
                omitted, resolved from ``token.allowed_tenants`` when it names
                exactly one tenant.
            token: Verified/attenuated caller token (v1alpha7 Phase E2). When
                provided, the tenant guard (check 0) enforces the request's
                tenant is within the token's scope — fail-closed, no token
                means the guard is skipped for backward compatibility with
                call sites that haven't been migrated to pass one yet.

        Returns:
            MiddlewareResult with allow/block decision.
        """
        start = time.monotonic()
        result = MiddlewareResult()

        if not self._config.shield_enabled:
            result.processing_ms = (time.monotonic() - start) * 1000
            return result

        try:
            # Check 0: tenant guard. Same fail-closed semantics as Shield's
            # gRPC _resolve_tenant_id (Router Scan path): a request carrying
            # tenant context must be within the token's allowed_tenants; a
            # multi-tenant token with no resolvable tenant is rejected rather
            # than silently defaulting. Runs before injection/PII/size checks
            # since it's the cheapest and strictest gate.
            if token is not None:
                effective_tenant = tenant
                if not effective_tenant:
                    allowed = token.allowed_tenants
                    if len(allowed) == 1:
                        effective_tenant = allowed[0]
                    else:
                        # Empty or ambiguous (multiple) allowed_tenants with no
                        # explicit tenant: unresolvable — fail closed rather than
                        # guess. admin:all tokens are expected to already be
                        # narrowed to a single tenant by attenuation before
                        # reaching this guard (DelegationChain.attenuate).
                        result.allowed = False
                        result.reason = (
                            "Cannot resolve tenant for pre-LLM guard: token has "
                            f"{'no' if not allowed else 'multiple'} allowed_tenants "
                            "and no tenant was specified."
                        )
                        result.processing_ms = (time.monotonic() - start) * 1000
                        return result

                if not token.can_access_tenant(effective_tenant):
                    result.allowed = False
                    result.reason = f"Tenant access denied: {effective_tenant}"
                    result.processing_ms = (time.monotonic() - start) * 1000
                    return result

            # Check 1: Request size limit
            if len(user_input) > self._config.request_size_limit:
                result.allowed = False
                result.reason = f"Request exceeds size limit ({len(user_input)} > {self._config.request_size_limit})"
                result.processing_ms = (time.monotonic() - start) * 1000
                return result

            # Check 2: Shield firewall (injection + jailbreak)
            shield_result = self._shield.check(user_input, context)
            result.shield_result = shield_result

            if shield_result.blocked:
                result.allowed = False
                result.reason = shield_result.reason
                result.processing_ms = (time.monotonic() - start) * 1000
                return result

            # Check 3: PII detection
            if self._pii_validator:
                pii_result = self._pii_validator.check(user_input)
                if not pii_result.passed:
                    result.pii_detected = True
                    result.allowed = False
                    result.reason = pii_result.reason
                    result.processing_ms = (time.monotonic() - start) * 1000
                    return result

            # Check 4: RAG context validation
            if self._rag_validator and rag_chunks:
                _safe_chunks, flagged = self._rag_validator.filter_chunks(rag_chunks)
                result.rag_flagged = flagged
                if flagged:
                    logger.warning(
                        "RAG chunks filtered: %d/%d removed (req=%s)",
                        len(flagged),
                        len(rag_chunks),
                        request_id,
                    )

        except Exception as e:
            logger.error("Shield middleware error: %s", e)
            if not self._config.fail_open:
                result.allowed = False
                result.reason = f"Shield error: {e}"

        result.processing_ms = (time.monotonic() - start) * 1000

        if self._config.log_allowed and result.allowed:
            logger.debug(
                "Shield ALLOWED (%.1fms, req=%s, tenant=%s)",
                result.processing_ms,
                request_id,
                tenant,
            )

        return result


__all__ = [
    "ShieldMiddleware",
    "MiddlewareConfig",
    "MiddlewareResult",
]
