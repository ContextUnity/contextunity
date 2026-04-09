"""RAG retrieval module (orchestration + ranking + formatting).

This package is intentionally *lazy-imported* to avoid cycles with `cu.router.cortex`.
Import from here for DX; heavy modules are loaded on first attribute access.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from cu.router.modules.retrieval.rag.citations import CitationBuilder, build_citations
    from cu.router.modules.retrieval.rag.formatting.citations import format_citations_to_ui
    from cu.router.modules.retrieval.rag.models import Citation, RetrievedDoc
    from cu.router.modules.retrieval.rag.pipeline import RetrievalPipeline as RagPipeline
    from cu.router.modules.retrieval.rag.pipeline import RetrievalResult as RagResult
    from cu.router.modules.retrieval.rag.ranking import rerank_documents
    from cu.router.modules.retrieval.rag.runtime import (
        get_runtime_settings,
        use_runtime_settings,
    )
    from cu.router.modules.retrieval.rag.settings import (
        RagRetrievalSettings,
        get_effective_data_store_id,
        get_rag_retrieval_settings,
        resolve_data_store_id,
    )
    from cu.router.modules.retrieval.rag.types import (
        RawCitation,
        RuntimeRagSettings,
        SourceType,
        UICitation,
    )

__all__ = [
    "RagPipeline",
    "RagResult",
    "rerank_documents",
    "RagRetrievalSettings",
    "get_rag_retrieval_settings",
    "resolve_data_store_id",
    "get_effective_data_store_id",
    "use_runtime_settings",
    "get_runtime_settings",
    "build_citations",
    "CitationBuilder",
    "format_citations_to_ui",
    "SourceType",
    "UICitation",
    "RetrievedDoc",
    "RawCitation",
    "RuntimeRagSettings",
    "Citation",
]

_EXPORTS: dict[str, str] = {
    "RagPipeline": "cu.router.modules.retrieval.rag.pipeline.RetrievalPipeline",
    "RagResult": "cu.router.modules.retrieval.rag.pipeline.RetrievalResult",
    "rerank_documents": "cu.router.modules.retrieval.rag.ranking.rerank_documents",
    "RagRetrievalSettings": "cu.router.modules.retrieval.rag.settings.RagRetrievalSettings",
    "get_rag_retrieval_settings": "cu.router.modules.retrieval.rag.settings.get_rag_retrieval_settings",
    "resolve_data_store_id": "cu.router.modules.retrieval.rag.settings.resolve_data_store_id",
    "get_effective_data_store_id": "cu.router.modules.retrieval.rag.settings.get_effective_data_store_id",
    "use_runtime_settings": "cu.router.modules.retrieval.rag.runtime.use_runtime_settings",
    "get_runtime_settings": "cu.router.modules.retrieval.rag.runtime.get_runtime_settings",
    "build_citations": "cu.router.modules.retrieval.rag.citations.build_citations",
    "CitationBuilder": "cu.router.modules.retrieval.rag.citations.CitationBuilder",
    "format_citations_to_ui": "cu.router.modules.retrieval.rag.formatting.citations.format_citations_to_ui",
    "SourceType": "cu.router.modules.retrieval.rag.types.SourceType",
    "UICitation": "cu.router.modules.retrieval.rag.types.UICitation",
    "RetrievedDoc": "cu.router.modules.retrieval.rag.models.RetrievedDoc",
    "RawCitation": "cu.router.modules.retrieval.rag.types.RawCitation",
    "RuntimeRagSettings": "cu.router.modules.retrieval.rag.types.RuntimeRagSettings",
    "Citation": "cu.router.modules.retrieval.rag.models.Citation",
}


def __getattr__(name: str) -> Any:
    if name not in _EXPORTS:
        raise AttributeError(name)
    path = _EXPORTS[name]
    mod_name, attr = path.rsplit(".", 1)
    mod = importlib.import_module(mod_name)
    return getattr(mod, attr)
