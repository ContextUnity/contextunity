"""Shared typed contracts for bounded option classification."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CLASSIFICATION_MAX_OPTIONS = 10
CLASSIFICATION_MAX_SUBJECT_CHARS = 2048
CLASSIFICATION_MAX_DESCRIPTION_CHARS = 512


class JevClassificationOption(BaseModel):
    """One stable authorized option and its bounded description."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        hide_input_in_errors=True,
    )

    option_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
    description: str = Field(min_length=1, max_length=CLASSIFICATION_MAX_DESCRIPTION_CHARS)

    @field_validator("description")
    @classmethod
    def _description_is_nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("option descriptions must not be blank")
        return value


class JevClassificationRequest(BaseModel):
    """Bound a subject to a unique, closed set of authorized options."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        hide_input_in_errors=True,
    )

    subject: str = Field(min_length=1, max_length=CLASSIFICATION_MAX_SUBJECT_CHARS)
    options: list[JevClassificationOption] = Field(min_length=0, max_length=CLASSIFICATION_MAX_OPTIONS)

    @field_validator("subject")
    @classmethod
    def _subject_is_nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("classification subject must not be blank")
        return value

    @field_validator("options")
    @classmethod
    def _option_ids_are_unique(cls, value: list[JevClassificationOption]) -> list[JevClassificationOption]:
        ids = [option.option_id for option in value]
        if len(ids) != len(set(ids)):
            raise ValueError("classification option IDs must be unique")
        return value


class JevClassificationResult(BaseModel):
    """Closed classification outcome with an optional diagnostic confidence."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        hide_input_in_errors=True,
    )

    status: Literal["selected", "no_match", "uncertain"]
    selected_option_id: str | None
    reason_code: Literal["selected", "no_match", "uncertain"]
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    margin: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _selection_shape(self) -> JevClassificationResult:
        if self.status == "selected":
            if self.selected_option_id is None:
                raise ValueError("selected results require exactly one option ID")
        elif self.selected_option_id is not None:
            raise ValueError("non-selection results must not contain an option ID")
        if self.reason_code != self.status:
            raise ValueError("reason code must match the closed result status")
        return self


def validate_jev_classification_result(
    result: JevClassificationResult,
    request: JevClassificationRequest,
) -> JevClassificationResult:
    """Require selected output to remain inside the request's authorized option set."""
    if result.status == "selected" and result.selected_option_id not in {
        option.option_id for option in request.options
    }:
        raise ValueError("selected option ID is not in the submitted options")
    return result
