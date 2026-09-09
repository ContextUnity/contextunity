"""Shared strict validation boundary for source-backed BrainCell contracts."""

from __future__ import annotations

from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.types import is_object_mapping, is_object_sequence
from pydantic import ConfigDict, model_validator


def _reject_nul(value: object) -> None:
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("Cell-source fields must not contain NUL")
        return
    if is_object_mapping(value):
        for key, item in value.items():
            _reject_nul(key)
            _reject_nul(item)
        return
    if is_object_sequence(value):
        for item in value:
            _reject_nul(item)


class CellSourcePayloadModel(StrictPayloadModel):
    """Strict source-contract base with backend-neutral persisted text validation."""

    model_config = ConfigDict(strict=True, extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def reject_nul(cls, value: object) -> object:
        _reject_nul(value)
        return value


__all__ = ("CellSourcePayloadModel",)
