from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from contextunity.core.tokens import ContextToken
from contextunity.core.types import JsonDict

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.memory.auto_extract import (
    ConversationMessage,
    extract_candidates,
    reset_auto_extract_coordinator,
    run_auto_extract,
)
from contextunity.router.modules.models.types import ModelRequest, ModelResponse

from .memory.auto_extract_test_support import (
    _MODEL_ID,
    RecordingBrainClient,
    _conversation_ref,
    _fixture_extractor,
    _job_from_conversation,
    _model_response,
    _policy_from_config,
)

pytest_plugins = ("cortex.memory.auto_extract_fixtures",)


@pytest.mark.asyncio
async def test_same_conversation_record_hash_idempotent(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
):
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        job = _job_from_conversation(conv)
        assert job is not None
        brain = RecordingBrainClient()

        policy = _policy_from_config(enabled_config)
        first = await run_auto_extract(
            job,
            access_token=access_token,
            policy=policy,
            brain_client=brain,
            extractor=_fixture_extractor,
        )
        second = await run_auto_extract(
            job,
            access_token=access_token,
            policy=policy,
            brain_client=brain,
            extractor=_fixture_extractor,
        )

        assert first["accepted"] >= 1
        assert second["accepted"] >= 1
        assert len(brain.upserts) >= 2
        assert brain.upserts[0]["content_hash"] == brain.upserts[1]["content_hash"]
        assert len(brain.enqueues) >= 2
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_injected_extractor_drives_runtime_contract(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
):
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        job = _job_from_conversation(conv)
        assert job is not None
        candidates = await extract_candidates(
            job.messages,
            model_id="openai/test-extractor",
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            conversation_record_ref=job.conversation_record_ref,
            extractor=_fixture_extractor,
        )
        assert candidates
        brain = RecordingBrainClient()
        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=_policy_from_config(enabled_config),
            brain_client=brain,
            extractor=_fixture_extractor,
        )
        assert result["accepted"] >= 1
        assert brain.upserts
        assert brain.upserts[0]["source_type"] == "auto_extract"
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_production_extractor_uses_configured_model_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.registry import model_registry

    calls: list[tuple[str, str | None]] = []
    privacy_calls: list[str] = []

    class _ConfiguredModel:
        async def generate(self, request: ModelRequest, **_kwargs: object) -> ModelResponse:
            assert "Conversation:" in request.parts[0].text
            assert "content the user says not to remember" in request.parts[0].text
            assert request.response_format == "json_object"
            return _model_response(
                text=(
                    '{"facts":[{"cell_kind":"fact",'
                    '"content":"User prefers concise answers",'
                    '"confidence":0.91}]}'
                ),
            )

    def _create_llm(model_id: str, **kwargs: object) -> _ConfiguredModel:
        tenant_id = kwargs.get("tenant_id")
        calls.append((model_id, tenant_id if isinstance(tenant_id, str) else None))
        return _ConfiguredModel()

    async def _privacy_invoke(
        model: _ConfiguredModel,
        request: ModelRequest,
        _config: object,
        **kwargs: object,
    ) -> ModelResponse:
        privacy_calls.append(str(kwargs.get("node_name")))
        return await model.generate(request)

    monkeypatch.setattr(model_registry, "create_llm", _create_llm)
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.node_executors.llm_invocation.generate_with_node_privacy",
        _privacy_invoke,
    )
    candidates = await extract_candidates(
        [ConversationMessage(role="user", content="I prefer concise answers")],
        model_id=_MODEL_ID,
        tenant_id="tenant-a",
        user_id="user-a",
        conversation_record_ref=_conversation_ref("conversation_record-a"),
    )

    assert calls == [(_MODEL_ID, "tenant-a")]
    assert privacy_calls == ["auto_extract"]
    assert [candidate.content for candidate in candidates] == ["User prefers concise answers"]
    assert candidates[0].confidence == 0.91


@pytest.mark.asyncio
async def test_production_extractor_rejects_invalid_model_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.modules.models.base import BaseLLM
    from contextunity.router.modules.models.registry import model_registry
    from contextunity.router.modules.models.types import FinalTextEvent, ModelStreamEvent

    class _InvalidModel(BaseLLM):
        def __init__(self) -> None:
            super().__init__(provider="test", model_name="invalid")

        async def _generate(self, _request: ModelRequest) -> ModelResponse:
            return _model_response(
                text='{"facts":[{"cell_kind":"document","content":"bad"}]}',
            )

        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            _ = request
            yield FinalTextEvent(text="")

    monkeypatch.setattr(
        model_registry,
        "create_llm",
        lambda _model_id, **_kwargs: _InvalidModel(),
    )

    with pytest.raises(ValueError, match="invalid response"):
        await extract_candidates(
            [ConversationMessage(role="user", content="Remember this")],
            model_id=_MODEL_ID,
            tenant_id="tenant-a",
            user_id="user-a",
            conversation_record_ref=_conversation_ref("conversation_record-a"),
        )


@pytest.mark.asyncio
async def test_injected_extractor_ignores_assistant_only_facts(enabled_config: RouterConfig):
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        messages = [
            ConversationMessage(role="user", content="Hello"),
            ConversationMessage(role="assistant", content="Response with fact 9."),
        ]
        candidates = await extract_candidates(
            messages,
            model_id="openai/test-extractor",
            tenant_id="acme_backend",
            user_id="user-1",
            conversation_record_ref=_conversation_ref("conversation_record-1"),
            extractor=_fixture_extractor,
        )
        assert candidates == []
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()
