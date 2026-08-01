"""Generic private ingestion pipeline and source-normalisation helpers."""

from __future__ import annotations

from .config import (
    ensure_directories_exist,
    get_assets_paths,
    get_plugin_source_dir,
    load_config,
)
from .core.batch import BatchResult, batch_transform, batch_validate, chunked, filter_by_indices
from .core.loaders import FileLoaderMixin, LoadedFile, iter_files, load_text_files, read_text_file
from .core.plugins import IngestionPlugin
from .core.prompts import (
    qa_rephrase_question_prompt,
    qa_validate_answer_prompt,
    qa_validate_question_prompt,
    video_validate_segment_prompt,
)
from .core.registry import get_all_plugins, get_plugin_class, register_plugin
from .core.types import IngestionMetadata, RawData, ShadowRecord
from .core.utils import (
    normalize_ambiguous_unicode,
    normalize_clean_text,
    parallel_map,
    resolve_workers,
)
from .settings import IngestionConfig
from .stages.persona import build_persona
from .stages.preprocess import preprocess_to_clean_text
from .stages.report import build_ingestion_report
from .stages.store import read_raw_data_jsonl, write_shadow_records_jsonl

__all__ = [
    "BatchResult",
    "FileLoaderMixin",
    "IngestionConfig",
    "IngestionMetadata",
    "IngestionPlugin",
    "LoadedFile",
    "RawData",
    "ShadowRecord",
    "batch_transform",
    "batch_validate",
    "build_ingestion_report",
    "build_persona",
    "chunked",
    "ensure_directories_exist",
    "filter_by_indices",
    "get_all_plugins",
    "get_assets_paths",
    "get_plugin_class",
    "get_plugin_source_dir",
    "iter_files",
    "load_config",
    "load_text_files",
    "normalize_ambiguous_unicode",
    "normalize_clean_text",
    "parallel_map",
    "preprocess_to_clean_text",
    "qa_rephrase_question_prompt",
    "qa_validate_answer_prompt",
    "qa_validate_question_prompt",
    "read_raw_data_jsonl",
    "read_text_file",
    "register_plugin",
    "resolve_workers",
    "video_validate_segment_prompt",
    "write_shadow_records_jsonl",
]
