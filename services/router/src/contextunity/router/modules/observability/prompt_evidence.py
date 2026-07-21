"""Default-deny prompt evidence contract for terminal execution traces."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW

from contextunity.router.modules.observability.evidence_validation import (
    validate_canonical_identifier,
)

MAX_REDACTED_PREVIEW_LENGTH = 512
REDACTION_POLICY_VERSION = "contextunity.prompt-redaction/v1"

_SENSITIVE_SYSTEM_PREVIEW = re.compile(
    r"(?i)(bearer\s+\S+|(?:api[_-]?key|token|password|secret)\s*[:=]\s*\S+|"
    r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})"
)


def redact_prompt_preview(value: str) -> str:
    """Default-deny all free-form user content with one closed preview value."""
    return USER_PROMPT_REDACTED_PREVIEW if value else ""


@dataclass(frozen=True, slots=True)
class PromptEvidence:
    """Bounded prompt UX evidence without registered prompt contents."""

    role: Literal["user", "system"]
    redacted_preview: str
    redaction_policy_version: Literal["contextunity.prompt-redaction/v1"] = REDACTION_POLICY_VERSION
    prompt_ref: str | None = None
    prompt_version: str | None = None

    def __post_init__(self) -> None:
        """Require exact refs and default-deny free-form user prompt content."""
        if self.role not in ("user", "system"):
            raise ValueError("unsupported prompt evidence role")
        if len(self.redacted_preview) > MAX_REDACTED_PREVIEW_LENGTH:
            raise ValueError("redacted prompt preview is too large")
        if self.role == "user" and self.redacted_preview != USER_PROMPT_REDACTED_PREVIEW:
            raise ValueError("user prompt evidence must use the closed redacted preview")
        if self.role == "system" and _SENSITIVE_SYSTEM_PREVIEW.search(self.redacted_preview):
            raise ValueError("redacted prompt preview contains sensitive content")
        validate_canonical_identifier(
            self.redaction_policy_version,
            field_name="redaction_policy_version",
        )
        if (self.prompt_ref is None) != (self.prompt_version is None):
            raise ValueError("prompt_ref and prompt_version must be provided together")
        if self.prompt_ref is not None:
            validate_canonical_identifier(self.prompt_ref, field_name="prompt_ref")
            validate_canonical_identifier(
                self.prompt_version or "",
                field_name="prompt_version",
            )
        if self.role == "system" and self.prompt_ref is None:
            raise ValueError("system prompt evidence requires an exact prompt ref and version")


__all__ = [
    "MAX_REDACTED_PREVIEW_LENGTH",
    "PromptEvidence",
    "REDACTION_POLICY_VERSION",
    "redact_prompt_preview",
]
