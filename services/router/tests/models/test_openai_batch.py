"""OpenAI Batch model-key defaults and explicit override coverage."""

import pytest
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, JsonValue

from contextunity.router.core import RouterConfig
from contextunity.router.modules.models.llm import openai_batch
from contextunity.router.modules.models.llm.openai_batch_payload import (
    build_batch_request_jsonl_line,
)


class _BatchClientFake:
    """Capture the batch requests without touching the OpenAI SDK."""

    def __init__(self, _config: RouterConfig) -> None:
        self.requests: list[openai_batch.BatchRequest] = []

    async def create_batch(
        self, requests: list[openai_batch.BatchRequest], *, description: str | None = None
    ) -> openai_batch.BatchJob:
        del description
        self.requests.extend(requests)
        return openai_batch.BatchJob(id="batch-1", status="validating", created_at=0)


def test_batch_request_default_and_explicit_model_key_are_preserved() -> None:
    assert (
        openai_batch.BatchRequest(custom_id="default", messages=[]).model == "openai/gpt-5.6-luna"
    )
    assert (
        openai_batch.BatchRequest(custom_id="explicit", messages=[], model="openai/custom").model
        == "openai/custom"
    )


def test_batch_jsonl_omits_luna_controls_and_preserves_legacy_controls() -> None:
    luna_line = build_batch_request_jsonl_line(
        custom_id="luna",
        messages=[],
        model="openai/gpt-5.6-luna",
        temperature=None,
        max_tokens=None,
        response_format=None,
    )
    legacy_line = build_batch_request_jsonl_line(
        custom_id="legacy",
        messages=[],
        model="gpt-4o",
        temperature=0.3,
        max_tokens=256,
        response_format=None,
    )

    assert json_loads(luna_line) == {
        "custom_id": "luna",
        "method": "POST",
        "url": "/v1/chat/completions",
        "body": {"model": "gpt-5.6-luna", "messages": []},
    }
    assert json_loads(legacy_line) == {
        "custom_id": "legacy",
        "method": "POST",
        "url": "/v1/chat/completions",
        "body": {"model": "gpt-4o", "messages": [], "temperature": 0.3, "max_tokens": 256},
    }


@pytest.mark.parametrize("temperature,max_tokens", [(0.0, None), (None, 128), (0.0, 128)])
def test_luna_batch_controls_fail_closed(temperature: float | None, max_tokens: int | None) -> None:
    with pytest.raises(ValueError, match="do not support temperature or max_tokens"):
        build_batch_request_jsonl_line(
            custom_id="luna",
            messages=[],
            model="openai/gpt-5.6-luna",
            temperature=temperature,
            max_tokens=max_tokens,
            response_format=None,
        )


@pytest.mark.anyio
async def test_simple_batch_uses_luna_when_omitted_and_keeps_explicit_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _BatchClientFake(RouterConfig())

    def batch_client_factory(_config: RouterConfig) -> _BatchClientFake:
        return client

    monkeypatch.setattr(openai_batch, "OpenAIBatchClient", batch_client_factory)
    messages: list[JsonValue] = []
    requests: list[JsonDict] = [{"id": "row-1", "messages": messages}]

    await openai_batch.run_batch_completions(RouterConfig(), requests, wait=False)
    await openai_batch.run_batch_completions(
        RouterConfig(), requests, model="openai/custom", wait=False
    )

    assert [request.model for request in client.requests] == [
        "openai/gpt-5.6-luna",
        "openai/custom",
    ]
