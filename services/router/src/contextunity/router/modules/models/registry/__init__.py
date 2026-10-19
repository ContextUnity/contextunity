"""Model registry -- unified provider resolution, fallback chains, and cost tracking for LLMs and embeddings."""

from __future__ import annotations

from .core import ModelKey, Registry
from .main import ModelRegistry, model_registry

__all__ = [
    "ModelRegistry",
    "model_registry",
    "ModelKey",
    "Registry",
]
