"""Small, strict response-evidence helpers for the OpenAI Chat Completions boundary."""

from __future__ import annotations

from .types import ReasoningEffort


def response_model(response: object) -> str | None:
    """Return a non-blank model identifier actually returned by the API."""
    value: object = getattr(response, "model", None)
    if isinstance(value, str):
        normalized = value.strip()
        return normalized or None
    return None


def usage_counter(usage: object, attribute: str) -> int | None:
    """Read an API counter without turning absent or malformed evidence into zero."""
    value: object = getattr(usage, attribute, None)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def gpt54_allows_temperature(*, model_name: str, reasoning_effort: ReasoningEffort | None) -> bool:
    """Return whether the documented GPT-5.4 no-reasoning mode accepts temperature."""
    return model_name.lower().startswith("gpt-5.4") and reasoning_effort == "none"
