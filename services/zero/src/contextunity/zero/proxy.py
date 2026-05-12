"""contextunity.zero Proxy Service — standalone privacy proxy.

contextunity.zero runs as an independent service that intercepts LLM calls,
strips PII, injects personas, and restores PII in responses.

Deployment modes:
1. HTTP proxy (default) — intercepts REST calls to LLM providers
2. gRPC sidecar — sits next to contextunity.router as an interceptor
3. Library mode — imported directly by contextunity.router

This module implements the HTTP proxy mode using a lightweight ASGI server.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

from contextunity.core import get_contextunit_logger
from contextunity.zero.anonymizer import Anonymizer
from contextunity.zero.config import ZeroConfig, get_config
from contextunity.zero.masking import EntityRule, MappingStore, MaskingConfig
from contextunity.zero.masking.encryption import EphemeralAES256Backend
from contextunity.zero.persona import PersonaEngine
from contextunity.zero.schemas import ZeroStats

logger = get_contextunit_logger(__name__)

__all__ = ["ProxyService", "ProxyRequest", "ProxyResponse"]


@dataclass
class ProxyRequest:
    """Incoming request to the privacy proxy.

    Attributes:
        prompt: The raw prompt text (may contain PII).
        session_id: Session for consistent masking.
        persona_name: Override persona template.
        metadata: Extra metadata to pass through.
        entity_rules: Project-specific PII rules to merge with server defaults.
                      These are added ON TOP of the server's DEFAULT_MASKING_CONFIG.
    """

    prompt: str
    session_id: str = ""
    persona_name: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    entity_rules: list[EntityRule] = field(default_factory=list)


@dataclass
class ProxyResponse:
    """Response from the privacy proxy.

    Attributes:
        anonymized_prompt: The prompt with PII replaced by tokens.
        persona_injected: Whether persona was injected.
        entities_masked: Number of PII entities found.
        entity_types: Types of entities detected.
        session_id: Session used for masking.
        latency_ms: Processing latency in milliseconds.
    """

    anonymized_prompt: str
    persona_injected: bool = False
    entities_masked: int = 0
    entity_types: list[str] = field(default_factory=list)
    session_id: str = ""
    latency_ms: float = 0.0


@dataclass
class DeanonymizeRequest:
    """Request to restore PII in LLM response."""

    text: str
    session_id: str


class ProxyService:
    """Standalone privacy proxy service.

    Manages per-session anonymizers with ephemeral AES-256 encryption.
    Sessions are isolated — one session's tokens cannot decode another's data.

    Usage:
        service = ProxyService.create(masking_config=my_config)

        # Anonymize before LLM call
        resp = service.anonymize(ProxyRequest(prompt="Доктор Іваненко...", session_id="s1"))
        # resp.anonymized_prompt has PII replaced

        # After LLM responds, deanonymize
        restored = service.deanonymize(DeanonymizeRequest(text=llm_response, session_id="s1"))
    """

    def __init__(
        self,
        masking_config: MaskingConfig,
        config: ZeroConfig | None = None,
        persona_engine: PersonaEngine | None = None,
    ) -> None:
        self._masking_config = masking_config
        self._config = config or get_config()
        self._persona_engine = persona_engine or PersonaEngine()
        self._key_ttl = self._config.session_key_ttl_seconds

        # Per-session anonymizers (session_id → Anonymizer)
        self._sessions: dict[str, Anonymizer] = {}
        self._session_created: dict[str, float] = {}

        # Stats
        self._total_requests = 0
        self._total_entities = 0

    @classmethod
    def create(
        cls,
        masking_config: MaskingConfig | None = None,
        config: ZeroConfig | None = None,
    ) -> ProxyService:
        """Create proxy service from config.

        Args:
            masking_config: PII masking rules. Defaults to DEFAULT_MASKING_CONFIG
                which includes patterns for names, phones, emails, and RNOKPP.
            config: ZeroConfig. If None, loads from environment.
        """
        if masking_config is None:
            from contextunity.zero.masking import DEFAULT_MASKING_CONFIG

            masking_config = DEFAULT_MASKING_CONFIG

        return cls(
            masking_config=masking_config,
            config=config,
        )

    def _get_or_create_session(
        self,
        session_id: str,
        extra_rules: list[EntityRule] | None = None,
    ) -> Anonymizer:
        """Get or create an anonymizer for a session.

        Each session gets its own MappingStore with ephemeral AES-256 encryption.

        Args:
            session_id: Session identifier.
            extra_rules: Project-specific EntityRules to merge with server defaults.
                         Only applied when creating a NEW session (ignored for existing).
        """
        if session_id in self._sessions:
            return self._sessions[session_id]

        # Create new session with ephemeral encryption
        try:
            encryption = EphemeralAES256Backend(key_ttl_seconds=self._key_ttl)
        except ImportError:
            from contextunity.zero.masking.encryption import PlaintextBackend

            logger.warning(
                "cryptography not installed — using PlaintextBackend (INSECURE). "
                "Install cryptography for AES-256 encryption."
            )
            encryption = PlaintextBackend()  # type: ignore[assignment]

        # Merge server defaults with project-specific rules
        if extra_rules:
            merged_config = MaskingConfig(
                column_rules=self._masking_config.column_rules,
                text_entity_rules=[
                    *self._masking_config.text_entity_rules,
                    *extra_rules,
                ],
                drop_columns=self._masking_config.drop_columns,
                transform_columns=self._masking_config.transform_columns,
                token_style=self._masking_config.token_style,
            )
        else:
            merged_config = self._masking_config

        store = MappingStore(
            session_id=session_id,
            encryption=encryption,
        )
        anonymizer = Anonymizer(store=store, config=merged_config)
        self._sessions[session_id] = anonymizer
        self._session_created[session_id] = time.monotonic()

        if extra_rules:
            logger.debug(
                "Created session '%s' with %d extra rules (total: %d)",
                session_id,
                len(extra_rules),
                len(merged_config.text_entity_rules),
            )
        else:
            logger.debug("Created session '%s' with ephemeral AES-256 encryption", session_id)
        return anonymizer

    def anonymize(self, request: ProxyRequest) -> ProxyResponse:
        """Anonymize a prompt — strip PII, optionally inject persona.

        Args:
            request: ProxyRequest with prompt and session info.
                     If request.entity_rules is non-empty, those rules
                     are merged with server defaults for this session.

        Returns:
            ProxyResponse with anonymized prompt.
        """
        start = time.perf_counter()
        session_id = request.session_id or f"ephemeral-{id(request)}"
        anonymizer = self._get_or_create_session(
            session_id,
            extra_rules=request.entity_rules or None,
        )

        # Step 1: Anonymize
        result = anonymizer.anonymize(request.prompt)
        prompt = result.text

        # Step 2: Persona injection
        persona_injected = False
        if self._config.persona_enabled and request.persona_name:
            try:
                persona = self._persona_engine.create_persona(request.persona_name, session_id=session_id)
                prompt = persona.inject_into_prompt(prompt)
                persona_injected = True
            except KeyError:
                logger.warning("Unknown persona '%s'", request.persona_name)

        elapsed = (time.perf_counter() - start) * 1000
        self._total_requests += 1
        self._total_entities += result.entities_masked

        return ProxyResponse(
            anonymized_prompt=prompt,
            persona_injected=persona_injected,
            entities_masked=result.entities_masked,
            entity_types=sorted(result.entity_types),
            session_id=session_id,
            latency_ms=elapsed,
        )

    def deanonymize(self, request: DeanonymizeRequest) -> str:
        """Restore PII in LLM response.

        Args:
            request: DeanonymizeRequest with text and session_id.

        Returns:
            Text with PII tokens replaced by original values.

        Raises:
            KeyError: If the session doesn't exist (expired or never created).
        """
        anonymizer = self._sessions.get(request.session_id)
        if anonymizer is None:
            raise KeyError(f"Session '{request.session_id}' not found. It may have been destroyed or never created.")
        return anonymizer.deanonymize(request.text)

    def destroy_session(self, session_id: str) -> None:
        """Destroy a session and wipe its keys from RAM.

        After this call, NO data from this session can be decrypted.
        """
        anonymizer = self._sessions.pop(session_id, None)
        self._session_created.pop(session_id, None)
        if anonymizer:
            anonymizer.reset()
            logger.info("Destroyed session '%s' — keys wiped from RAM", session_id)

    def cleanup_expired_sessions(self, max_age_seconds: int | None = None) -> int:
        """Destroy sessions older than max_age.

        Args:
            max_age_seconds: Max session age. Default: session_key_ttl_seconds.

        Returns:
            Number of sessions destroyed.
        """
        max_age = max_age_seconds or self._key_ttl
        cutoff = time.monotonic() - max_age
        expired = [sid for sid, created in self._session_created.items() if created < cutoff]
        for sid in expired:
            self.destroy_session(sid)
        if expired:
            logger.info("Cleaned up %d expired sessions", len(expired))
        return len(expired)

    def get_stats(self) -> ZeroStats:
        """Service statistics."""
        return {
            "active_sessions": len(self._sessions),
            "total_requests": self._total_requests,
            "total_entities_masked": self._total_entities,
            "config_enabled": self._config.zero_enabled,
            "encryption": "AES-256-GCM (ephemeral)",
        }

    async def run_cleanup_loop(self, interval_seconds: int = 300) -> None:
        """Background task to clean up expired sessions periodically."""
        while True:
            await asyncio.sleep(interval_seconds)
            self.cleanup_expired_sessions()
