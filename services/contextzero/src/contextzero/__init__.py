"""ContextZero — Privacy proxy, PII anonymization, and persona engine for ContextUnity.

Proxy Service (standalone):
    from contextzero import ProxyService, ProxyRequest
    service = ProxyService.create(masking_config=my_config)
    resp = service.anonymize(ProxyRequest(prompt="...", session_id="s1"))
    restored = service.deanonymize(DeanonymizeRequest(text=llm_resp, session_id="s1"))

Privacy Middleware (library mode):
    from contextzero import PrivacyMiddleware
    middleware = PrivacyMiddleware.from_config()
    response, ctx = await middleware.process(prompt, llm_call)

QA Bulk Testing:
    from contextzero.qa import BulkRunner, PromptCase
    runner = BulkRunner(middleware=middleware)
    report = await runner.run(cases, llm_call, concurrency=10)

Anonymizer (low-level):
    from contextzero import Anonymizer
    anon = Anonymizer(store=store, config=masking_config)
    result = anon.anonymize("text with PII")

PII Masking (Sandwich Architecture):
    from contextzero.masking import PIIMasker, PIIUnmasker, MappingStore
    from contextzero.masking import MaskingConfig, EntityRule
    from contextzero.masking.encryption import EphemeralAES256Backend

Persona Engine:
    from contextzero import PersonaEngine, PersonaTemplate, Persona

Configuration:
    from contextzero import ZeroConfig, get_config

LangGraph Privacy Pipeline (requires langgraph):
    from contextzero.graph import build_zero_graph, compile_zero_graph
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
from contextzero.proxy import (
    DeanonymizeRequest,
    ProxyRequest,
    ProxyResponse,
    ProxyService,
)

__all__ = [
    # Proxy Service
    "ProxyService",
    "ProxyRequest",
    "ProxyResponse",
    "DeanonymizeRequest",
    # Privacy Pipeline (library mode)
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


# Lazy-load graph module to avoid requiring langgraph when not needed
def __getattr__(name: str):
    """Lazy-load graph components."""
    _graph_exports = {"ZeroState", "build_zero_graph", "compile_zero_graph"}
    if name in _graph_exports:
        from contextzero import graph as _graph_mod

        return getattr(_graph_mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
