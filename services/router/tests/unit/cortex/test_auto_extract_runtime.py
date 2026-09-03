from __future__ import annotations

import pytest
from contextunity.core.tokens import ContextToken
from contextunity.core.types import JsonDict

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.memory.auto_extract import (
    ConversationMessage,
    ExtractedCellCandidate,
    extract_candidates,
    reset_auto_extract_coordinator,
    run_auto_extract,
)

from .memory.auto_extract_test_support import (
    RecordingBrainClient,
    conversation_ref,
    fixture_extractor,
    fixture_job,
    policy_from_config,
)

pytest_plugins = ("tests.unit.cortex.memory.auto_extract_fixtures",)


@pytest.mark.asyncio
async def test_same_conversation_record_hash_idempotent(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
) -> None:
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        job = fixture_job(phase3_fixtures)
        brain = RecordingBrainClient()

        policy = policy_from_config(enabled_config)
        first = await run_auto_extract(
            job,
            access_token=access_token,
            policy=policy,
            brain_client=brain,
            extractor=fixture_extractor,
        )
        second = await run_auto_extract(
            job,
            access_token=access_token,
            policy=policy,
            brain_client=brain,
            extractor=fixture_extractor,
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
) -> None:
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        job = fixture_job(phase3_fixtures)
        candidates = await extract_candidates(
            job.messages,
            model_id="openai/test-extractor",
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            conversation_record_ref=job.conversation_record_ref,
            extractor=fixture_extractor,
        )
        assert candidates
        brain = RecordingBrainClient()
        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=policy_from_config(enabled_config),
            brain_client=brain,
            extractor=fixture_extractor,
        )
        assert result["accepted"] >= 1
        assert brain.upserts
        assert brain.upserts[0]["source_type"] == "auto_extract"
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_injected_extractor_ignores_assistant_only_facts(
    enabled_config: RouterConfig,
) -> None:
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
            conversation_record_ref=conversation_ref("conversation_record-1"),
            extractor=fixture_extractor,
        )
        assert candidates == []
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_cost_budget_rejection_does_not_construct_model_or_touch_brain(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
) -> None:
    """A catalog-proven budget rejection is terminal before model or Brain I/O."""
    enabled_config.memory.auto_extract.max_cost_usd = 0.000_000_1
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        job = fixture_job(phase3_fixtures)
        brain = RecordingBrainClient()
        events: list[str] = []

        async def observe(event_type: str, payload: JsonDict) -> None:
            del payload
            events.append(event_type)

        async def forbidden_extractor(
            messages: list[ConversationMessage], *, model_id: str
        ) -> list[ExtractedCellCandidate]:
            del messages, model_id
            raise AssertionError("budget-rejected extraction must not invoke a model")

        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=policy_from_config(enabled_config),
            brain_client=brain,
            extractor=forbidden_extractor,
            emit_terminal_event=observe,
        )

        assert result.get("skipped") is True
        assert result.get("reason") == "pinned_model_budget_exceeded"
        assert brain.query_synapses_calls == []
        assert brain.upserts == []
        assert brain.enqueues == []
        assert brain.synapses_recorded == []
        assert events == ["router.model.rejected", "model_selection_failed"]
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


pytestmark = pytest.mark.ordinary
