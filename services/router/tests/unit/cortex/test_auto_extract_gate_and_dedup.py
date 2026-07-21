from __future__ import annotations

from collections.abc import Coroutine

import pytest
from contextunity.core.tokens import ContextToken
from contextunity.core.types import JsonDict

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.memory.auto_extract import (
    AutoExtractJob,
    ConversationMessage,
    ResolvedAutoExtractPolicy,
    extract_candidates,
    maybe_schedule_auto_extract,
    reset_auto_extract_coordinator,
)

from .memory.auto_extract_test_support import (
    RecordingBrainClient,
    _conversation_ref,
    _fixture_extractor,
    _job_from_conversation,
    _state_with_token,
    asyncio_sleep_zero,
)

pytest_plugins = ("cortex.memory.auto_extract_fixtures",)


@pytest.mark.asyncio
async def test_short_conversation_skips_extraction(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
):
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        convs = phase3_fixtures["conversations"]["acme_backend"]
        short_conv = convs[1]
        job = _job_from_conversation(short_conv)
        assert job is not None
        assert len(job.messages) == 2

        enabled_config.memory.auto_extract.min_messages = 3
        set_core_config(enabled_config)

        state = _state_with_token(
            access_token,
            session_id="s1",
            messages=[{"role": m.role, "content": m.content} for m in job.messages],
        )
        maybe_schedule_auto_extract(
            state=state, conversation_record_ref=_conversation_ref("ep-short")
        )
        await asyncio_sleep_zero()

        candidates = await extract_candidates(
            job.messages,
            model_id="openai/test-extractor",
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            conversation_record_ref=job.conversation_record_ref,
            extractor=_fixture_extractor,
        )
        assert candidates
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_hash_dedup_does_not_mark_empty_extraction(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
    monkeypatch: pytest.MonkeyPatch,
):
    import asyncio

    import contextunity.router.cortex.memory.auto_extract as auto_extract_mod

    runs: list[str] = []

    async def _track_run(
        job: AutoExtractJob,
        *,
        access_token: ContextToken,
        policy: ResolvedAutoExtractPolicy,
        brain_client: RecordingBrainClient | None = None,
        extractor: object | None = None,
        **_kwargs: object,
    ) -> dict[str, object]:
        del access_token, policy, brain_client, extractor, _kwargs
        runs.append(job.conversation_record_id)
        return {"accepted": 0}

    def _schedule_inline(coro: Coroutine[object, object, object]) -> None:
        asyncio.get_running_loop().create_task(coro)

    monkeypatch.setattr(auto_extract_mod, "run_auto_extract", _track_run)
    monkeypatch.setattr(auto_extract_mod, "_schedule_background", _schedule_inline)
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        messages = [
            ConversationMessage(role=str(m["role"]), content=str(m["content"]))
            for m in conv["messages"]
        ]
        state = _state_with_token(
            access_token,
            session_id="s1",
            trace_id="run-1",
            messages=[{"role": m.role, "content": m.content} for m in messages],
        )
        maybe_schedule_auto_extract(state=state, conversation_record_ref=_conversation_ref("ep-1"))
        await asyncio.sleep(0.05)
        maybe_schedule_auto_extract(state=state, conversation_record_ref=_conversation_ref("ep-2"))
        await asyncio.sleep(0.05)
        assert runs == [
            str(_conversation_ref("ep-1").record_id),
            str(_conversation_ref("ep-2").record_id),
        ]
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_hash_dedup_allows_extract_when_conversation_changed(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
    monkeypatch: pytest.MonkeyPatch,
):
    import asyncio

    import contextunity.router.cortex.memory.auto_extract as auto_extract_mod

    runs: list[str] = []

    async def _track_run(
        job: AutoExtractJob,
        *,
        access_token: ContextToken,
        policy: ResolvedAutoExtractPolicy,
        brain_client: RecordingBrainClient | None = None,
        extractor: object | None = None,
        **_kwargs: object,
    ) -> dict[str, object]:
        del access_token, policy, brain_client, extractor, _kwargs
        runs.append(job.conversation_record_id)
        return {"accepted": 0}

    def _schedule_inline(coro: Coroutine[object, object, object]) -> None:
        asyncio.get_running_loop().create_task(coro)

    monkeypatch.setattr(auto_extract_mod, "run_auto_extract", _track_run)
    monkeypatch.setattr(auto_extract_mod, "_schedule_background", _schedule_inline)
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        base_messages = [
            {"role": str(m["role"]), "content": str(m["content"])} for m in conv["messages"]
        ]
        state1 = _state_with_token(
            access_token,
            session_id="s1",
            trace_id="run-1",
            messages=base_messages,
        )
        maybe_schedule_auto_extract(state=state1, conversation_record_ref=_conversation_ref("ep-1"))
        await asyncio.sleep(0.05)

        changed_messages = [
            *base_messages,
            {"role": "user", "content": "I also prefer TypeScript for backend work."},
        ]
        state2 = _state_with_token(
            access_token,
            session_id="s1",
            trace_id="run-2",
            messages=changed_messages,
        )
        maybe_schedule_auto_extract(state=state2, conversation_record_ref=_conversation_ref("ep-2"))
        await asyncio.sleep(0.05)
        assert runs == [
            str(_conversation_ref("ep-1").record_id),
            str(_conversation_ref("ep-2").record_id),
        ]
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_cooldown_blocks_changed_conversation_within_window(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    import contextunity.router.cortex.memory.auto_extract as auto_extract_mod

    runs: list[str] = []

    async def _track_run(
        job: AutoExtractJob,
        access_token: ContextToken,
        policy: ResolvedAutoExtractPolicy,
        brain_client: RecordingBrainClient | None = None,
        extractor: object | None = None,
        **_kwargs: object,
    ) -> dict[str, object]:
        del access_token, policy, brain_client, extractor, _kwargs
        runs.append(job.conversation_record_id)
        return {"accepted": 0}

    def _schedule_inline(coro: Coroutine[object, object, object]) -> None:
        asyncio.get_running_loop().create_task(coro)

    enabled_config.memory.auto_extract.graph_completion.enabled = False
    enabled_config.memory.auto_extract.user_message.enabled = True
    enabled_config.memory.auto_extract.user_message.cooldown_seconds = 300
    monkeypatch.setattr(auto_extract_mod, "run_auto_extract", _track_run)
    monkeypatch.setattr(auto_extract_mod, "_schedule_background", _schedule_inline)
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        base_messages = [
            {"role": str(m["role"]), "content": str(m["content"])} for m in conv["messages"]
        ]
        state1 = _state_with_token(
            access_token,
            session_id="s1",
            trace_id="run-1",
            messages=base_messages,
        )
        maybe_schedule_auto_extract(
            state=state1,
            conversation_record_ref=_conversation_ref("ep-1"),
            trigger="user_message",
        )
        await asyncio.sleep(0.05)

        changed_messages = [
            *base_messages,
            {"role": "user", "content": "I also prefer TypeScript for backend work."},
        ]
        state2 = _state_with_token(
            access_token,
            session_id="s1",
            trace_id="run-2",
            messages=changed_messages,
        )
        maybe_schedule_auto_extract(
            state=state2,
            conversation_record_ref=_conversation_ref("ep-2"),
            trigger="user_message",
        )
        await asyncio.sleep(0.05)
        assert runs == [str(_conversation_ref("ep-1").record_id)]
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_budget_exceeded_does_not_record_dedup_state(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
    monkeypatch: pytest.MonkeyPatch,
):
    import asyncio

    import contextunity.router.cortex.memory.auto_extract as auto_extract_mod

    runs: list[str] = []

    async def _budget_fail(
        job: AutoExtractJob,
        *,
        access_token: ContextToken,
        policy: ResolvedAutoExtractPolicy,
        brain_client: RecordingBrainClient | None = None,
        extractor: object | None = None,
        **_kwargs: object,
    ) -> dict[str, object]:
        del access_token, policy, brain_client, extractor, _kwargs
        runs.append(job.conversation_record_id)
        return {"accepted": 0, "skipped": True, "reason": "budget_exceeded"}

    def _schedule_inline(coro: Coroutine[object, object, object]) -> None:
        asyncio.get_running_loop().create_task(coro)

    monkeypatch.setattr(auto_extract_mod, "run_auto_extract", _budget_fail)
    monkeypatch.setattr(auto_extract_mod, "_schedule_background", _schedule_inline)
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        messages = [
            ConversationMessage(role=str(m["role"]), content=str(m["content"]))
            for m in conv["messages"]
        ]
        state = _state_with_token(
            access_token,
            session_id="s1",
            trace_id="run-budget",
            messages=[{"role": m.role, "content": m.content} for m in messages],
        )
        maybe_schedule_auto_extract(
            state=state, conversation_record_ref=_conversation_ref("ep-budget-1")
        )
        await asyncio.sleep(0.05)
        maybe_schedule_auto_extract(
            state=state, conversation_record_ref=_conversation_ref("ep-budget-2")
        )
        await asyncio.sleep(0.05)
        assert runs == [
            str(_conversation_ref("ep-budget-1").record_id),
            str(_conversation_ref("ep-budget-2").record_id),
        ]
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()
