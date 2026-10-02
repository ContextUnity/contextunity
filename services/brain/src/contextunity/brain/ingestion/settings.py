"""Typed sections for private ingestion behavior and asset paths.

Core ``BrainConfig`` owns the default models used by ingestion stages.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import ClassVar, Literal

from contextunity.core.types import is_json_dict
from pydantic import BaseModel, ConfigDict, Field, field_validator


def _default_assets_folder() -> Path:
    # Default to a user-writable folder relative to the current working directory.
    # This avoids writing into site-packages when the library is installed.
    """Resolve the default ingestion assets folder from the working directory.

    Returns:
        ``assets/ingestion`` beneath the current working directory.
    """
    return Path.cwd() / "assets" / "ingestion"


class IngestionSection(BaseModel):
    """Worker count for private ingestion processing."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    workers: int = Field(default_factory=lambda: max(1, int(((os.cpu_count()) or 2) // 2)))


class TaxonomySection(BaseModel):
    """Taxonomy sampling limits, source types, categories, and model override."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    philosophy_focus: str = (
        "Extract core concepts, terminology, and relationships from the material."
    )
    include_types: list[str] = Field(default_factory=lambda: ["video", "book", "qa", "knowledge"])
    max_samples: int = Field(default=100, ge=1)
    # If empty, use core config: `core_cfg.models.ingestion.taxonomy.model`
    scan_model: str = ""
    hard_cap_samples: int = Field(default=500, ge=1)
    categories: dict[str, str] = Field(default_factory=dict)

    @field_validator("scan_model")
    @classmethod
    def _validate_model_key(cls, v: str) -> str:
        """Allow an empty taxonomy model override or a provider-qualified key.

        Args:
            v: Optional model reference; surrounding whitespace is trimmed.

        Returns:
            Trimmed reference or an empty string for the core-config default.

        Raises:
            ValueError: If a nonempty key lacks ``provider/name`` form.
        """
        vv = (v or "").strip()
        if vv and "/" not in vv:
            raise ValueError("taxonomy.scan_model must be a model key: 'provider/name'")
        return vv


class BookSection(BaseModel):
    """Toggle LLM topic extraction for books."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    llm_topic_extraction_enabled: bool = True


class QASection(BaseModel):
    """Q&A speaker, host, question, and answer processing settings."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    llm_speaker_detect_enabled: bool = False
    llm_question_filter_enabled: bool = True
    # Use an LLM to detect the session host when multiple speakers exist.
    # If disabled, preprocessing falls back to a heuristic (interaction_count / word_count).
    llm_host_detect_enabled: bool = False
    llm_question_validation_enabled: bool = True
    llm_answer_validation_enabled: bool = True
    corrections: dict[str, str] = Field(default_factory=dict)

    @field_validator("corrections", mode="before")
    @classmethod
    def _validate_corrections(cls, v: object) -> dict[str, str]:
        """Coerce Q&A correction table keys and values to strings.

        Args:
            v: JSON object of correction pairs.

        Returns:
            String-to-string correction mapping.

        Raises:
            ValueError: If the value is null or not an object.
        """
        if v is None:
            raise ValueError("qa.corrections must be a table/dict, not null")
        if is_json_dict(v):
            return {str(k): str(val) for k, val in v.items()}
        raise ValueError("qa.corrections must be a table/dict")


class VideoSection(BaseModel):
    """Video transcript cleaning, summarization, and validation settings."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    llm_clean_enabled: bool = False
    llm_clean_batch_size: int = Field(default=40, ge=1)
    corrections: dict[str, str] = Field(default_factory=dict)
    llm_summary_enabled: bool = False
    llm_summary_batch_size: int = Field(default=15, ge=1)
    llm_summary_max_sentences: int = Field(default=3, ge=1, le=10)
    llm_segment_validation_enabled: bool = True
    llm_segment_validation_batch_size: int = Field(default=50, ge=1)

    @field_validator("corrections", mode="before")
    @classmethod
    def _validate_corrections(cls, v: object) -> dict[str, str]:
        """Coerce video correction table keys and values to strings.

        Args:
            v: JSON object of correction pairs.

        Returns:
            String-to-string correction mapping.

        Raises:
            ValueError: If the value is null or not an object.
        """
        if v is None:
            raise ValueError("video.corrections must be a table/dict, not null")
        if is_json_dict(v):
            return {str(k): str(val) for k, val in v.items()}
        raise ValueError("video.corrections must be a table/dict")


class WebSection(BaseModel):
    """Web crawling limits, URL filters, timeout, and summary settings."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    url_file: str = "url.toml"
    force_reindex: bool = False
    user_agent: str = "ContextbrainIngestionBot/1.0 (+https://example.com/bot)"
    llm_summary_enabled: bool = True
    llm_summary_max_chars: int = Field(default=8000, ge=100)
    llm_summary_output_chars: int = Field(default=240, ge=10)
    crawl_enabled: bool = False
    crawl_max_pages: int = Field(default=200, ge=1)
    crawl_max_depth: int = Field(default=2, ge=0)
    crawl_include_subdomains: bool = False
    crawl_concurrency: int = Field(default=4, ge=1, le=64)
    timeout_s: float = Field(default=20.0, ge=1.0)
    crawl_skip_url_substrings: list[str] = Field(
        default_factory=lambda: ["/cart", "/checkout", "/wp-admin", "/login", "/wp-login"]
    )


class PersonaSection(BaseModel):
    """Persona sampling inputs and output limits."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    enabled: bool = False
    output_path: str = "persona.txt"
    persona_name: str = "Speaker Name"
    tone_sample_globs: list[str] = Field(
        default_factory=lambda: ["clean_text/qa.jsonl", "clean_text/video.jsonl"]
    )
    tone_sample_count: int = Field(default=50, ge=1)
    tone_max_chars_per_sample: int = Field(default=500, ge=50)
    bio_globs: list[str] = Field(default_factory=lambda: ["clean_text/knowledge.jsonl"])
    bio_include_full_text: bool = True
    max_output_tokens: int = Field(default=8192, ge=256, le=65536)


class NerSection(BaseModel):
    """Named entity recognition mode, model, and confidence threshold."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    mode: Literal["llm", "spacy", "transformers"] = "llm"
    model: str = ""
    entity_types: list[str] = Field(default_factory=list)
    min_confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class KeyphrasesSection(BaseModel):
    """LLM keyphrase extraction limits and model override."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    mode: Literal["llm"] = "llm"
    max_phrases: int = Field(default=15, ge=1, le=50)
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)
    model: str = ""


class EnrichmentSection(BaseModel):
    """Enable optional entity and keyphrase enrichment stages."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    ner_enabled: bool = False
    keyphrases_enabled: bool = False
    ner: NerSection = Field(default_factory=NerSection)
    keyphrases: KeyphrasesSection = Field(default_factory=KeyphrasesSection)


class ModelsSection(BaseModel):
    """Optional ingestion model references stored in ingestion settings."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    ingestion_taxonomy_model: str = ""
    ingestion_preprocess_model: str = ""
    ingestion_persona_model: str = ""
    ingestion_json_model: str = ""
    ingestion_ner_model: str = ""
    ingestion_keyphrases_model: str = ""

    @field_validator(
        "ingestion_taxonomy_model",
        "ingestion_preprocess_model",
        "ingestion_persona_model",
        "ingestion_json_model",
        "ingestion_ner_model",
        "ingestion_keyphrases_model",
        mode="before",
    )
    @classmethod
    def _validate_model_key(cls, v: object) -> str:
        """Coerce an optional model reference to a trimmed string.

        Args:
            v: Optional model reference or value converted to text.

        Returns:
            Empty string when unset, otherwise a trimmed model key.

        Raises:
            ValueError: If a nonempty key lacks ``provider/name`` form.
        """
        if v is None:
            return ""
        value = str(v).strip()
        if not value:
            return ""
        if "/" not in value:
            raise ValueError("model key must be 'provider/name'")
        return value


class LocalSection(BaseModel):
    """Local vLLM and Ollama endpoint overrides."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    vllm_base_url: str = ""
    ollama_base_url: str = ""


class ValidationSection(BaseModel):
    """Minimum chunk length and uppercase-start validation settings."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    min_chunk_length: int = Field(default=50, ge=1)
    require_uppercase_start: bool = True


class PluginDir(BaseModel):
    """Directory name for one ingestion plugin's assets."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    dir: str


class PluginsSection(BaseModel):
    """Asset directory names for each ingestion plugin."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    video: PluginDir = Field(default_factory=lambda: PluginDir(dir="video"))
    book: PluginDir = Field(default_factory=lambda: PluginDir(dir="book"))
    qa: PluginDir = Field(default_factory=lambda: PluginDir(dir="qa"))
    web: PluginDir = Field(default_factory=lambda: PluginDir(dir="web"))
    knowledge: PluginDir = Field(default_factory=lambda: PluginDir(dir="knowledge"))


class PathsSection(BaseModel):
    """Configured ingestion input, output, and processing directories."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    assets_folder: Path = Field(default_factory=_default_assets_folder)
    source_dir: str = "source"
    clean_text_dir: str = "clean_text"
    shadow_dir: str = "shadow"
    upload_dir: str = "output"
    processing_dir: str = "_processing"

    @field_validator("assets_folder", mode="before")
    @classmethod
    def _coerce_path(cls, v: object) -> Path:
        """Convert a nonblank path string or use the working-directory default.

        Args:
            v: ``Path``, nonblank string, or any value treated as unset.

        Returns:
            Existing ``Path``, parsed string path, or default assets folder.
        """
        if isinstance(v, Path):
            return v
        if isinstance(v, str) and v.strip():
            return Path(v)
        return _default_assets_folder()


class IngestionConfig(BaseModel):
    """Combine typed private ingestion settings and asset path resolution."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    ingestion: IngestionSection = Field(default_factory=IngestionSection)
    taxonomy: TaxonomySection = Field(default_factory=TaxonomySection)
    book: BookSection = Field(default_factory=BookSection)
    qa: QASection = Field(default_factory=QASection)
    video: VideoSection = Field(default_factory=VideoSection)
    web: WebSection = Field(default_factory=WebSection)
    persona: PersonaSection = Field(default_factory=PersonaSection)
    enrichment: EnrichmentSection = Field(default_factory=EnrichmentSection)
    models: ModelsSection = Field(default_factory=ModelsSection)
    local: LocalSection = Field(default_factory=LocalSection)
    validation: ValidationSection = Field(default_factory=ValidationSection)
    plugins: PluginsSection = Field(default_factory=PluginsSection)
    paths: PathsSection = Field(default_factory=PathsSection)

    def assets_paths(self) -> dict[str, Path]:
        """Resolve named ingestion directories from the configured assets root.

        Returns:
            Paths for assets, source, clean text, shadow, upload, processing,
            and taxonomy. Relative assets roots resolve against ``Path.cwd``.
        """
        assets_folder = self.paths.assets_folder
        if not assets_folder.is_absolute():
            assets_folder = Path.cwd() / assets_folder

        upload_dir = assets_folder / self.paths.upload_dir
        return {
            "assets_folder": assets_folder,
            "source": assets_folder / self.paths.source_dir,
            "clean_text": assets_folder / self.paths.clean_text_dir,
            "shadow": assets_folder / self.paths.shadow_dir,
            "upload": upload_dir,
            "processing": upload_dir / self.paths.processing_dir,
            "taxonomy": assets_folder / "taxonomy.json",
        }


__all__ = ["IngestionConfig"]
