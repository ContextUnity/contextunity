"""ContextZero — Privacy proxy, PII anonymization, and persona engine for ContextUnity.

Core Privacy Pipeline:
    from contextzero import PrivacyMiddleware
    middleware = PrivacyMiddleware.from_config()
    response, ctx = await middleware.process(prompt, llm_call)

Anonymizer (lower-level):
    from contextzero import Anonymizer
    anon = Anonymizer(store=store, config=masking_config)
    result = anon.anonymize("text with PII")
    restored = anon.deanonymize(llm_response)

PII Masking (Sandwich Architecture):
    from contextzero.masking import PIIMasker, PIIUnmasker, MappingStore
    from contextzero.masking import MaskingConfig, EntityRule

Persona Engine:
    from contextzero import PersonaEngine, PersonaTemplate, Persona
    engine = PersonaEngine()
    persona = engine.create_persona("professional")

Configuration:
    from contextzero import ZeroConfig, get_config
"""

from contextzero.anonymizer import AnonymizationResult, Anonymizer
from contextzero.config import ZeroConfig, get_config
from contextzero.masking import (
    EntityRule,
    MappingStore,
    MaskingConfig,
    PIIMasker,
    PIIUnmasker,
)
from contextzero.middleware import PrivacyContext, PrivacyMiddleware
from contextzero.persona import Persona, PersonaEngine, PersonaTemplate

__all__ = [
    # Privacy Pipeline
    "PrivacyMiddleware",
    "PrivacyContext",
    # Anonymizer
    "Anonymizer",
    "AnonymizationResult",
    # Persona Engine
    "PersonaEngine",
    "PersonaTemplate",
    "Persona",
    # Masking
    "PIIMasker",
    "PIIUnmasker",
    "MappingStore",
    "MaskingConfig",
    "EntityRule",
    # Config
    "ZeroConfig",
    "get_config",
]
