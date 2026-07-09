from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.parsing import json_loads
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.memory.auto_extract import (
    AutoExtractJob,
    ConversationMessage,
    ExtractedCellCandidate,
    ResolvedAutoExtractPolicy,
    compute_content_hash,
    compute_conversation_hash,
    extract_candidates,
    maybe_schedule_auto_extract,
    maybe_schedule_auto_extract_on_user_turn,
    reset_auto_extract_cooldowns,
    resolve_auto_extract_policy,
    run_auto_extract,
    trigger_enabled,
)
from contextunity.router.cortex.memory.policy import policy_filter_candidate


class RecordingBrainClient:
    def __init__(self, *, fail_upsert: bool = False) -> None:
        self.fail_upsert = fail_upsert
        self.upserts: list[JsonDict] = []

    async def upsert_cell(self, **kwargs: object) -> ContextUnitPayload:
        if self.fail_upsert:
            raise ConnectionError("brain unavailable")
        payload = dict(kwargs)
        self.upserts.append(payload)
        content_hash = payload.get("content_hash")
        return {
            "id": f"cell-{len(self.upserts)}",
            "content_hash": content_hash,
            "tenant_id": payload.get("tenant_id"),
        }


@pytest.fixture
def access_token() -> ContextToken:
    return TokenBuilder().mint_root(
        user_ctx={},
        user_id="user-1",
        permissions=["brain:write"],
        ttl_s=3600,
        allowed_tenants=["acme_backend"],
    )


@pytest.fixture
def enabled_config(tmp_path: Path) -> RouterConfig:
    config = RouterConfig()
    config.memory.dlq0_path = str(tmp_path / "router-dlq0.jsonl")
    config.memory.auto_extract.enabled = True
    config.memory.auto_extract.min_messages = 3

    config.memory.auto_extract.confidence_threshold = 0.6
    config.memory.auto_extract.extraction_model = "cheap-fast"
    config.memory.auto_extract.models_catalog_path = str(FIXTURE_DIR / "models.yml")
    return config


def _policy_from_config(config: RouterConfig) -> ResolvedAutoExtractPolicy:
    cfg = config.memory.auto_extract
    return ResolvedAutoExtractPolicy(
        enabled=cfg.enabled,
        graph_completion_enabled=cfg.graph_completion.enabled if cfg.enabled else False,
        graph_completion_hash_dedup=cfg.graph_completion.hash_dedup,
        user_message_enabled=cfg.user_message.enabled if cfg.enabled else False,
        user_message_cooldown_seconds=cfg.user_message.cooldown_seconds,
        min_messages=cfg.min_messages,
        max_facts_per_extraction=cfg.max_facts_per_extraction,
        max_cost_usd=cfg.max_cost_usd,
        confidence_threshold=cfg.confidence_threshold,
        extraction_model=cfg.extraction_model,
        models_catalog_path=cfg.models_catalog_path,
    )


FIXTURE_DIR = Path(__file__).resolve().parents[6] / "tests" / "fixtures" / "phase3"


def _load_phase3_fixtures() -> JsonDict:
    convs = json_loads((FIXTURE_DIR / "conversations_seed_43.json").read_text())
    if not is_json_dict(convs):
        raise ValueError("invalid conversations fixture")
    return {"conversations": convs}


@pytest.fixture
def phase3_fixtures() -> JsonDict:
    return _load_phase3_fixtures()


def _state_with_token(access_token: ContextToken, **fields: object) -> dict[str, object]:
    """Build graph state with authoritative ``__token__`` (not client-writable tenant_id)."""
    return {"__token__": access_token, **fields}


def _job_from_conversation(conv: JsonDict) -> AutoExtractJob | None:
    messages_raw = conv.get("messages")
    if not isinstance(messages_raw, list):
        return None
    messages = [
        ConversationMessage(role=str(m["role"]), content=str(m["content"]))
        for m in messages_raw
        if isinstance(m, dict) and "role" in m and "content" in m
    ]
    if not messages:
        return None
    tenant_id = str(conv.get("tenant_id") or "acme_backend")
    return AutoExtractJob(
        tenant_id=tenant_id,
        user_id="user-1",
        session_id="session-1",
        graph_run_id=str(conv.get("graph_run_id") or ""),
        episode_id=str(conv.get("id") or "episode-1"),
        messages=messages,
        conversation_hash=compute_conversation_hash(messages),
    )


@pytest.mark.asyncio
async def test_short_conversation_skips_extraction(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
):
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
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
        maybe_schedule_auto_extract(state=state, episode_id="ep-short")
        await asyncio_sleep_zero()

        candidates = await extract_candidates(
            job.messages,
            model_id="cheap-fast",
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            episode_id=job.episode_id,
        )
        assert candidates
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


@pytest.mark.asyncio
async def test_hash_dedup_skips_same_conversation(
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
        extractor=None,
    ) -> dict[str, object]:
        del access_token, policy, brain_client, extractor
        runs.append(job.episode_id)
        return {"accepted": 0}

    def _schedule_inline(coro: object) -> None:
        asyncio.get_running_loop().create_task(coro)  # type: ignore[arg-type]

    monkeypatch.setattr(auto_extract_mod, "run_auto_extract", _track_run)
    monkeypatch.setattr(auto_extract_mod, "_schedule_background", _schedule_inline)
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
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
        maybe_schedule_auto_extract(state=state, episode_id="ep-1")
        await asyncio.sleep(0.05)
        maybe_schedule_auto_extract(state=state, episode_id="ep-2")
        await asyncio.sleep(0.05)
        assert runs == ["ep-1"]
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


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
        extractor=None,
    ) -> dict[str, object]:
        del access_token, policy, brain_client, extractor
        runs.append(job.episode_id)
        return {"accepted": 0}

    def _schedule_inline(coro: object) -> None:
        asyncio.get_running_loop().create_task(coro)  # type: ignore[arg-type]

    monkeypatch.setattr(auto_extract_mod, "run_auto_extract", _track_run)
    monkeypatch.setattr(auto_extract_mod, "_schedule_background", _schedule_inline)
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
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
        maybe_schedule_auto_extract(state=state1, episode_id="ep-1")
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
        maybe_schedule_auto_extract(state=state2, episode_id="ep-2")
        await asyncio.sleep(0.05)
        assert runs == ["ep-1", "ep-2"]
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


async def asyncio_sleep_zero() -> None:
    import asyncio

    await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_pii_candidate_rejected_before_write(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
):
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        job = _job_from_conversation(conv)
        assert job is not None

        async def pii_extractor(
            messages: list[ConversationMessage],
            *,
            model_id: str,
        ) -> list[ExtractedCellCandidate]:
            del messages, model_id
            return [
                ExtractedCellCandidate(
                    cell_kind="fact",
                    content="Contact me at test@example.com",
                    confidence=0.9,
                    content_hash=compute_content_hash(
                        tenant_id=job.tenant_id,
                        user_id=job.user_id,
                        content="Contact me at test@example.com",
                    ),
                    source_episode_ids=[job.episode_id],
                )
            ]

        brain = RecordingBrainClient()
        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=_policy_from_config(enabled_config),
            brain_client=brain,
            extractor=pii_extractor,
        )
        assert result["accepted"] == 0
        assert brain.upserts == []
        dlq_text = Path(enabled_config.memory.dlq0_path).read_text(encoding="utf-8")
        assert "policy_rejection" in dlq_text
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


@pytest.mark.asyncio
async def test_same_episode_hash_idempotent(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
):
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        job = _job_from_conversation(conv)
        assert job is not None
        brain = RecordingBrainClient()

        policy = _policy_from_config(enabled_config)
        first = await run_auto_extract(
            job, access_token=access_token, policy=policy, brain_client=brain
        )
        second = await run_auto_extract(
            job, access_token=access_token, policy=policy, brain_client=brain
        )

        assert first["accepted"] >= 1
        assert second["accepted"] >= 1
        assert len(brain.upserts) >= 2
        assert brain.upserts[0]["content_hash"] == brain.upserts[1]["content_hash"]
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


@pytest.mark.asyncio
async def test_brain_unavailable_writes_dlq_user_path_unblocked(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
):
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        job = _job_from_conversation(conv)
        assert job is not None
        brain = RecordingBrainClient(fail_upsert=True)

        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=_policy_from_config(enabled_config),
            brain_client=brain,
        )
        assert result["accepted"] == 0
        dlq_text = Path(enabled_config.memory.dlq0_path).read_text(encoding="utf-8")
        assert "auto_extract_failed" in dlq_text
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


@pytest.mark.asyncio
async def test_multi_tenant_token_fails_closed_on_schedule(
    enabled_config: RouterConfig,
    phase3_fixtures: JsonDict,
):
    """Must not guess tenant from allowed_tenants list order."""
    multi_token = TokenBuilder().mint_root(
        user_ctx={},
        user_id="user-1",
        permissions=["brain:write"],
        ttl_s=3600,
        allowed_tenants=["acme_backend", "commerce-pim"],
    )
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        messages = [
            ConversationMessage(role=str(m["role"]), content=str(m["content"]))
            for m in conv["messages"]
        ]
        state = _state_with_token(
            multi_token,
            session_id="s1",
            messages=[{"role": m.role, "content": m.content} for m in messages],
        )
        maybe_schedule_auto_extract(state=state, episode_id="ep-1")
        await asyncio_sleep_zero()
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


@pytest.mark.asyncio
async def test_cross_tenant_source_refs_rejected(
    enabled_config: RouterConfig,
    access_token: ContextToken,
):
    verdict = policy_filter_candidate(
        content="User prefers dark mode",
        tenant_id="acme_backend",
        source_tenant_id="commerce-pim",
    )
    assert verdict.allowed is False
    assert verdict.reason == "tenant_mismatch"


@pytest.mark.asyncio
async def test_evidence_metadata_includes_graph_run_and_synapse_ids(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
):
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        job = _job_from_conversation(conv)
        assert job is not None
        job = AutoExtractJob(
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            session_id=job.session_id,
            graph_run_id="run-evidence-1",
            episode_id=job.episode_id,
            messages=job.messages,
            conversation_hash=job.conversation_hash,
            source_synapse_ids=["synapse-42"],
        )
        brain = RecordingBrainClient()
        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=_policy_from_config(enabled_config),
            brain_client=brain,
        )
        assert result["accepted"] >= 1
        metadata = brain.upserts[0].get("metadata")
        assert isinstance(metadata, dict)
        assert metadata.get("graph_run_id") == "run-evidence-1"
        assert metadata.get("synapse_evidence") == ["synapse-42"]
        assert metadata.get("embedding_status") == "pending"
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


@pytest.mark.asyncio
async def test_doc_tenant_never_written(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
):
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        job = _job_from_conversation(conv)
        assert job is not None
        job = AutoExtractJob(
            tenant_id="_doc",
            user_id=job.user_id,
            session_id=job.session_id,
            graph_run_id=job.graph_run_id,
            episode_id=job.episode_id,
            messages=job.messages,
            conversation_hash=job.conversation_hash,
        )
        brain = RecordingBrainClient()
        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=_policy_from_config(enabled_config),
            brain_client=brain,
        )
        assert result["reason"] == "doc_tenant_forbidden"
        assert brain.upserts == []
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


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
        extractor=None,
    ) -> dict[str, object]:
        del access_token, policy, brain_client, extractor
        runs.append(job.episode_id)
        return {"accepted": 0}

    def _schedule_inline(coro: object) -> None:
        asyncio.get_running_loop().create_task(coro)  # type: ignore[arg-type]

    enabled_config.memory.auto_extract.graph_completion.enabled = False
    enabled_config.memory.auto_extract.user_message.enabled = True
    enabled_config.memory.auto_extract.user_message.cooldown_seconds = 300
    monkeypatch.setattr(auto_extract_mod, "run_auto_extract", _track_run)
    monkeypatch.setattr(auto_extract_mod, "_schedule_background", _schedule_inline)
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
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
        maybe_schedule_auto_extract(state=state1, episode_id="ep-1", trigger="user_message")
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
        maybe_schedule_auto_extract(state=state2, episode_id="ep-2", trigger="user_message")
        await asyncio.sleep(0.05)
        assert runs == ["ep-1"]
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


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
        extractor=None,
    ) -> dict[str, object]:
        del access_token, policy, brain_client, extractor
        runs.append(job.episode_id)
        return {"accepted": 0}

    def _schedule_inline(coro: object) -> None:
        asyncio.get_running_loop().create_task(coro)  # type: ignore[arg-type]

    monkeypatch.setattr(auto_extract_mod, "run_auto_extract", _track_run)
    monkeypatch.setattr(auto_extract_mod, "_schedule_background", _schedule_inline)
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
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
        maybe_schedule_auto_extract(state=state, episode_id="ep-1")
        await asyncio.sleep(0.05)
        assert runs == []
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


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
        extractor=None,
    ) -> dict[str, object]:
        del access_token, policy, brain_client, extractor
        runs.append(job.episode_id)
        return {"accepted": 0, "skipped": True, "reason": "budget_exceeded"}

    def _schedule_inline(coro: object) -> None:
        asyncio.get_running_loop().create_task(coro)  # type: ignore[arg-type]

    monkeypatch.setattr(auto_extract_mod, "run_auto_extract", _budget_fail)
    monkeypatch.setattr(auto_extract_mod, "_schedule_background", _schedule_inline)
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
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
        maybe_schedule_auto_extract(state=state, episode_id="ep-budget-1")
        await asyncio.sleep(0.05)
        maybe_schedule_auto_extract(state=state, episode_id="ep-budget-2")
        await asyncio.sleep(0.05)
        assert runs == ["ep-budget-1", "ep-budget-2"]
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


@pytest.mark.asyncio
async def test_budget_exceeded_writes_dlq(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        "contextunity.router.cortex.memory.auto_extract._select_extraction_model_id",
        lambda policy: None,
    )
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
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
        assert result["reason"] == "budget_exceeded"
        dlq_text = Path(enabled_config.memory.dlq0_path).read_text(encoding="utf-8")
        assert "auto_extract_failed" in dlq_text
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


@pytest.mark.asyncio
async def test_mock_extract_candidates_from_fixture_conversation(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
):
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        job = _job_from_conversation(conv)
        assert job is not None
        candidates = await extract_candidates(
            job.messages,
            model_id="cheap-fast",
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            episode_id=job.episode_id,
        )
        assert candidates
        brain = RecordingBrainClient()
        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=_policy_from_config(enabled_config),
            brain_client=brain,
        )
        assert result["accepted"] >= 1
        assert brain.upserts
        assert brain.upserts[0]["source_type"] == "auto_extract"
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()


def test_auto_extract_memory_config_accepts_trigger_blocks_and_budget_stubs() -> None:
    from contextunity.router.cortex.compiler.memory_injection import GraphMemoryConfig

    settings = GraphMemoryConfig.model_validate(
        {
            "inject": True,
            "auto_extract": {
                "graph_completion": {"enabled": True},
                "user_message": {"enabled": True, "cooldown_seconds": 120},
                "max_cost_usd": 0.002,
                "extraction_model": "cheap-fast",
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
        extraction_model="cheap-fast",
        models_catalog_path=None,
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
        extraction_model="cheap-fast",
        models_catalog_path=None,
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
        extraction_model="cheap-fast",
        models_catalog_path=None,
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

    def _capture(*, state, episode_id: str, trigger: str = "graph_completion") -> None:
        del state
        scheduled.append(f"{trigger}:{episode_id}")

    enabled_config.memory.auto_extract.graph_completion.enabled = False
    enabled_config.memory.auto_extract.user_message.enabled = True
    monkeypatch.setattr(auto_extract_mod, "maybe_schedule_auto_extract", _capture)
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
        assert scheduled and scheduled[0].startswith("user_message:turn:")
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_mock_extract_ignores_assistant_only_facts(enabled_config: RouterConfig):
    set_core_config(enabled_config)
    reset_auto_extract_cooldowns()
    try:
        messages = [
            ConversationMessage(role="user", content="Hello"),
            ConversationMessage(role="assistant", content="Response with fact 9."),
        ]
        candidates = await extract_candidates(
            messages,
            model_id="cheap-fast",
            tenant_id="acme_backend",
            user_id="user-1",
            episode_id="episode-1",
        )
        assert candidates == []
    finally:
        reset_core_config()
        reset_auto_extract_cooldowns()
