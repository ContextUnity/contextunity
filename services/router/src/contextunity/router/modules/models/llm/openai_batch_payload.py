"""OpenAI Batch JSONL request shaping with model-compatible controls."""

from contextunity.core.parsing import json_dumps
from contextunity.core.types import JsonDict

DEFAULT_OPENAI_BATCH_MODEL = "openai/gpt-5.6-luna"
_LUNA_MODEL_NAME = "gpt-5.6-luna"


def openai_model_name(model: str) -> str:
    """Translate an optional Router OpenAI key to the vendor model name."""
    return model.removeprefix("openai/")


def build_batch_request_jsonl_line(
    *,
    custom_id: str,
    messages: list[JsonDict],
    model: str,
    temperature: float | None,
    max_tokens: int | None,
    response_format: dict[str, str] | None,
) -> str:
    """Build one compatible Chat Completions Batch JSONL row.

    Luna does not accept Batch temperature or ``max_tokens``. Rejecting an
    explicitly controlled Luna request prevents silently changing its request.
    """
    vendor_model = openai_model_name(model)
    if vendor_model == _LUNA_MODEL_NAME and (temperature is not None or max_tokens is not None):
        raise ValueError("gpt-5.6-luna Batch requests do not support temperature or max_tokens")

    body: dict[str, object] = {"model": vendor_model, "messages": messages}
    if temperature is not None:
        body["temperature"] = temperature
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    if response_format is not None:
        body["response_format"] = response_format
    return json_dumps(
        {"custom_id": custom_id, "method": "POST", "url": "/v1/chat/completions", "body": body}
    )
