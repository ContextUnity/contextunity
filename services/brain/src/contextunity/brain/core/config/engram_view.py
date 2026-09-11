"""Fail-closed C0 source agreement for disposable Engram View gates."""

from __future__ import annotations

from pathlib import Path

from contextunity.core.config.env import read_credential
from contextunity.core.config.loader import load_config_file, read_service_file
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import ConfigMapping, is_json_dict
from pydantic import TypeAdapter

_BOOL = TypeAdapter(bool)
_INT = TypeAdapter(int)
_STR = TypeAdapter(str)
_GATES = (
    ("enabled", "brain_engram_view_enabled", "BRAIN_ENGRAM_VIEW_ENABLED", _BOOL),
    (
        "structured_codec_enabled",
        "brain_engram_view_structured_codec_enabled",
        "BRAIN_ENGRAM_VIEW_STRUCTURED_CODEC_ENABLED",
        _BOOL,
    ),
    ("codec", "brain_engram_view_codec", "BRAIN_ENGRAM_VIEW_CODEC", _STR),
    (
        "max_index_bytes",
        "brain_engram_view_max_index_bytes",
        "BRAIN_ENGRAM_VIEW_MAX_INDEX_BYTES",
        _INT,
    ),
    ("max_sections", "brain_engram_view_max_sections", "BRAIN_ENGRAM_VIEW_MAX_SECTIONS", _INT),
    (
        "minimum_savings_percent",
        "brain_engram_view_minimum_savings_percent",
        "BRAIN_ENGRAM_VIEW_MINIMUM_SAVINGS_PERCENT",
        _INT,
    ),
    (
        "max_fidelity_delta",
        "brain_engram_view_max_fidelity_delta",
        "BRAIN_ENGRAM_VIEW_MAX_FIDELITY_DELTA",
        _INT,
    ),
)


def _config_data(config_path: str | None) -> ConfigMapping:
    return load_config_file(Path(config_path)) if config_path else read_service_file("brain")


def validate_engram_view_gate_sources(config_path: str | None) -> None:
    """Reject conflicting YAML and environment gate values before merge precedence applies."""
    data = _config_data(config_path)
    raw_view = data.get("engram_view")
    if raw_view is None:
        view: ConfigMapping = {}
    elif is_json_dict(raw_view):
        view = raw_view
    else:
        raise ConfigurationError(
            "brain engram_view configuration must be a mapping", code="CONFIGURATION_ERROR"
        )
    for field, credential, env_name, adapter in _GATES:
        yaml_value = adapter.validate_python(view[field]) if field in view else None
        raw_env = read_credential(credential)
        env_value = adapter.validate_python(raw_env) if raw_env else None
        if yaml_value is not None and env_value is not None and yaml_value != env_value:
            raise ConfigurationError(
                f"brain engram_view.{field} conflicts with {env_name}",
                code="CONFIGURATION_ERROR",
            )


__all__ = ("validate_engram_view_gate_sources",)
