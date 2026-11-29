"""Configuration for Brain's default embedding provider."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class ModelsConfig(BaseModel):
    """Configuration for Brain's default embedding provider."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", populate_by_name=True)

    default_embeddings: str = "hf/sentence-transformers"
