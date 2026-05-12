"""contextunity.zero Middleware — integration layer for contextunity.router.

Provides the privacy proxy contract:
    request → anonymize → [persona inject] → LLM → deanonymize → response

This middleware wraps any LLM call function and transparently
applies anonymization + persona injection.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from contextunity.core import get_contextunit_logger
from contextunity.zero.anonymizer import AnonymizationResult, Anonymizer
from contextunity.zero.config import ZeroConfig, get_config
from contextunity.zero.masking import MappingStore
from contextunity.zero.masking.config import MaskingConfig
from contextunity.zero.persona import Persona, PersonaEngine
from contextunity.zero.schemas import MiddlewareStats

logger = get_contextunit_logger(__name__)

__all__ = ["PrivacyMiddleware", "PrivacyContext"]

# Type for an async LLM call function: (prompt: str, **kwargs) -> str
LLMCallable = Callable[..., Awaitable[str]]


@dataclass
class PrivacyContext:
    """Context object passed through the privacy pipeline.

    Captures metadata about what happened during anonymization/deanonymization.

    Attributes:
        anonymization: Result of the anonymization step.
        persona: Active persona (if any).
        original_prompt: The raw prompt before processing.
        anonymized_prompt: The prompt after PII masking.
        final_prompt: The prompt sent to LLM (after persona injection).
        raw_response: The raw LLM response.
        restored_response: The response after PII restoration.
    """

    anonymization: AnonymizationResult | None = None
    persona: Persona | None = None
    original_prompt: str = ""
    anonymized_prompt: str = ""
    final_prompt: str = ""
    raw_response: str = ""
    restored_response: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class PrivacyMiddleware:
    """Middleware that wraps LLM calls with privacy protection.

    Usage:
        middleware = PrivacyMiddleware.from_config()

        # Wrap an LLM call
        response, ctx = await middleware.process(
            prompt="Dr. Johnson prescribed treatment for patient Smith",
            llm_call=my_llm_function,
        )
        # response has PII restored, ctx has audit metadata

    Or use as a simple transform:
        anonymized = middleware.anonymize("text with PII")
        restored = middleware.deanonymize(llm_response)
    """

    def __init__(
        self,
        anonymizer: Anonymizer,
        persona_engine: PersonaEngine | None = None,
        config: ZeroConfig | None = None,
    ) -> None:
        self._anonymizer = anonymizer
        self._persona_engine = persona_engine or PersonaEngine()
        self._config = config or get_config()

    @classmethod
    def from_config(
        cls,
        masking_config: MaskingConfig | None = None,
        config: ZeroConfig | None = None,
    ) -> PrivacyMiddleware:
        """Create middleware from configuration.

        Args:
            masking_config: PII masking rules. Defaults to DEFAULT_MASKING_CONFIG.
            config: ZeroConfig. If None, loads from environment.
        """
        import uuid

        if masking_config is None:
            from contextunity.zero.masking import DEFAULT_MASKING_CONFIG

            masking_config = DEFAULT_MASKING_CONFIG

        cfg = config or get_config()
        store = MappingStore(session_id=str(uuid.uuid4()))
        anonymizer = Anonymizer(store=store, config=masking_config)
        return cls(anonymizer=anonymizer, config=cfg)

    async def process(
        self,
        prompt: str,
        llm_call: LLMCallable,
        *,
        session_id: str = "",
        persona_name: str | None = None,
        **llm_kwargs: Any,
    ) -> tuple[str, PrivacyContext]:
        """Process a prompt through the full privacy pipeline.

        Pipeline:
            1. Anonymize PII in prompt
            2. Inject persona (if enabled)
            3. Call LLM with sanitized prompt
            4. Deanonymize PII in response

        Args:
            prompt: Raw user prompt.
            llm_call: Async function that takes prompt + kwargs and returns text.
            session_id: Session ID for persona binding.
            persona_name: Override persona template name.
            **llm_kwargs: Additional kwargs passed to llm_call.

        Returns:
            Tuple of (restored_response, PrivacyContext).
        """
        ctx = PrivacyContext(original_prompt=prompt)

        # Step 1: Anonymize
        if self._config.anonymize_outbound:
            anon_result = self._anonymizer.anonymize(prompt)
            ctx.anonymization = anon_result
            ctx.anonymized_prompt = anon_result.text
        else:
            ctx.anonymized_prompt = prompt

        # Step 2: Persona injection
        active_prompt = ctx.anonymized_prompt
        if self._config.persona_enabled:
            pname = persona_name or self._config.default_persona
            try:
                persona = self._persona_engine.create_persona(pname, session_id=session_id)
                ctx.persona = persona
                active_prompt = persona.inject_into_prompt(active_prompt)
            except KeyError:
                logger.warning("Persona '%s' not found, skipping injection", pname)

        ctx.final_prompt = active_prompt

        # Step 3: Call LLM
        raw_response = await llm_call(active_prompt, **llm_kwargs)
        ctx.raw_response = raw_response

        # Step 4: Deanonymize
        if self._config.restore_inbound:
            ctx.restored_response = self._anonymizer.deanonymize(raw_response)
        else:
            ctx.restored_response = raw_response

        # Audit
        if self._config.audit_enabled:
            entities = ctx.anonymization.entities_masked if ctx.anonymization else 0
            logger.info(
                "contextunity.zero pipeline: %d entities masked, persona=%s",
                entities,
                ctx.persona.name if ctx.persona else "none",
            )

        return ctx.restored_response, ctx

    def anonymize(self, text: str) -> AnonymizationResult:
        """Anonymize text (sync convenience method)."""
        return self._anonymizer.anonymize(text)

    def deanonymize(self, text: str) -> str:
        """Deanonymize text (sync convenience method)."""
        return self._anonymizer.deanonymize(text)

    def get_stats(self) -> MiddlewareStats:
        """Get combined middleware stats."""
        return {
            "anonymizer": self._anonymizer.get_stats(),
            "config_enabled": self._config.zero_enabled,
            "persona_enabled": self._config.persona_enabled,
        }
