from __future__ import annotations

from collections.abc import Coroutine
from pathlib import Path

import pytest
from contextunity.core.tokens import ContextToken
from contextunity.core.types import JsonDict

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.memory.auto_extract import (
    AutoExtractJob,
    ResolvedAutoExtractPolicy,
    maybe_schedule_auto_extract,
    maybe_schedule_auto_extract_on_user_turn,
    reset_auto_extract_coordinator,
    resolve_auto_extract_policy,
    run_auto_extract,
    trigger_enabled,
)

from .memory.auto_extract_test_support import (
    RecordingBrainClient,
    _conversation_ref,
    _job_from_conversation,
    _policy_from_config,
    _state_with_token,
)

pytest_plugins = ("cortex.memory.auto_extract_fixtures",)


@pytest.mark.asyncio
async def test_graph_manifest_can_disable_auto_extract(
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

    monkeypatch.setattr(auto_extract_mod, "run_auto_extract", _track_run)
    monkeypatch.setattr(auto_extract_mod, "_schedule_background", _schedule_inline)
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        messages = [
            {"role": str(m["role"]), "content": str(m["content"])} for m in conv["messages"]
        ]
        state = _state_with_token(
            access_token,
            session_id="s1",
            trace_id="run-1",
            messages=messages,
            metadata={
                "graph_name": "demo:chat",
                "project_config": {
                    "graph": {
                        "chat": {
                            "config": {"memory": {"auto_extract": {"enabled": False}}},
                        }
                    }
                },
            },
        )
        maybe_schedule_auto_extract(state=state, conversation_record_ref=_conversation_ref("ep-1"))
        await asyncio.sleep(0.05)
        assert runs == []
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_budget_exceeded_writes_dlq(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
    monkeypatch: pytest.MonkeyPatch,
):
    from contextunity.router.conductor import ModelSelectionResult

    selection = ModelSelectionResult(
        status="rejected",
        selected_model=None,
        estimated_cost_usd=None,
        reason="budget_exhausted",
        candidates=(),
        q_value_evidence=(),
        fallback_reason="budget_exhausted",
        task_type="memory_extract",
        tenant_id="acme_backend",
        node_role="worker",
    )

    async def _no_model(**_kwargs: object) -> tuple[None, ModelSelectionResult]:
        return None, selection

    monkeypatch.setattr(
        "contextunity.router.cortex.memory.auto_extract.select_extraction_model",
        _no_model,
    )
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        job = _job_from_conversation(conv)
        assert job is not None
        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=_policy_from_config(enabled_config),
            brain_client=RecordingBrainClient(),
        )
        assert result["reason"] == "budget_exhausted"
        dlq_text = Path(enabled_config.memory.dlq0_path).read_text(encoding="utf-8")
        assert "model_selection_failed" in dlq_text
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


def test_auto_extract_memory_config_accepts_trigger_blocks_and_budget_stubs() -> None:
    from contextunity.router.cortex.compiler.memory_injection import GraphMemoryConfig

    settings = GraphMemoryConfig.model_validate(
        {
            "inject": True,
            "auto_extract": {
                "graph_completion": {"enabled": True},
                "user_message": {"enabled": True, "cooldown_seconds": 120},
                "max_cost_usd": 0.002,
                "extraction_model": "openai/test-extractor",
            },
        }
    )
    assert settings.auto_extract is not None
    assert settings.auto_extract.graph_completion is not None
    assert settings.auto_extract.graph_completion.enabled is True
    assert settings.auto_extract.user_message is not None
    assert settings.auto_extract.user_message.enabled is True
    assert settings.auto_extract.user_message.cooldown_seconds == 120
    assert settings.auto_extract.max_cost_usd == 0.002


def test_trigger_enabled_matrix() -> None:
    graph_only = ResolvedAutoExtractPolicy(
        enabled=True,
        graph_completion_enabled=True,
        graph_completion_hash_dedup=True,
        user_message_enabled=False,
        user_message_cooldown_seconds=0,
        min_messages=4,
        max_facts_per_extraction=5,
        max_cost_usd=0.001,
        confidence_threshold=0.65,
        extraction_model="openai/test-extractor",
        coordination_lease_seconds=300,
    )
    assert trigger_enabled(graph_only, "graph_completion") is True
    assert trigger_enabled(graph_only, "user_message") is False

    both = ResolvedAutoExtractPolicy(
        enabled=True,
        graph_completion_enabled=True,
        graph_completion_hash_dedup=True,
        user_message_enabled=True,
        user_message_cooldown_seconds=60,
        min_messages=4,
        max_facts_per_extraction=5,
        max_cost_usd=0.001,
        confidence_threshold=0.65,
        extraction_model="openai/test-extractor",
        coordination_lease_seconds=300,
    )
    assert trigger_enabled(both, "user_message") is True

    disabled = ResolvedAutoExtractPolicy(
        enabled=False,
        graph_completion_enabled=True,
        graph_completion_hash_dedup=True,
        user_message_enabled=True,
        user_message_cooldown_seconds=60,
        min_messages=4,
        max_facts_per_extraction=5,
        max_cost_usd=0.001,
        confidence_threshold=0.65,
        extraction_model="openai/test-extractor",
        coordination_lease_seconds=300,
    )
    assert trigger_enabled(disabled, "graph_completion") is False


@pytest.mark.asyncio
async def test_manifest_memory_overrides_triggers_and_budget(
    enabled_config: RouterConfig,
    access_token: ContextToken,
) -> None:
    enabled_config.memory.auto_extract.graph_completion.enabled = True
    enabled_config.memory.auto_extract.max_cost_usd = 0.001
    set_core_config(enabled_config)
    try:
        state = _state_with_token(
            access_token,
            metadata={
                "graph_name": "demo:chat",
                "project_config": {
                    "graph": {
                        "chat": {
                            "config": {
                                "memory": {
                                    "auto_extract": {
                                        "graph_completion": {"enabled": False},
                                        "user_message": {
                                            "enabled": True,
                                            "cooldown_seconds": 90,
                                        },
                                        "max_cost_usd": 0.005,
                                    }
                                }
                            }
                        }
                    }
                },
            },
        )
        policy = resolve_auto_extract_policy(state=state)
        assert policy.graph_completion_enabled is False
        assert policy.user_message_enabled is True
        assert policy.user_message_cooldown_seconds == 90
        assert policy.max_cost_usd == 0.005
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_user_turn_hook_schedules_with_user_message_trigger(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    import contextunity.router.cortex.memory.auto_extract as auto_extract_mod

    scheduled: list[str] = []

    def _capture(
        *, state: object, conversation_record_ref: object, trigger: str = "graph_completion"
    ) -> None:
        del state
        scheduled.append(f"{trigger}:{conversation_record_ref}")

    async def _append(*args: object, **kwargs: object) -> object:
        del args, kwargs
        return _conversation_ref("user-turn")

    enabled_config.memory.auto_extract.graph_completion.enabled = False
    enabled_config.memory.auto_extract.user_message.enabled = True
    monkeypatch.setattr(auto_extract_mod, "maybe_schedule_auto_extract", _capture)
    monkeypatch.setattr(
        "contextunity.router.core.conversation_history.append_router_conversation_record",
        _append,
    )
    set_core_config(enabled_config)
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        messages = [
            {"role": str(m["role"]), "content": str(m["content"])} for m in conv["messages"]
        ]
        state = _state_with_token(
            access_token,
            session_id="s1",
            messages=messages,
        )
        maybe_schedule_auto_extract_on_user_turn(state=state)
        await asyncio.sleep(0)
        assert scheduled and scheduled[0].startswith("user_message:")
    finally:
        reset_core_config()
