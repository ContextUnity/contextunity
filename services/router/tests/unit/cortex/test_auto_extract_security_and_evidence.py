from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import JsonDict

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.memory.auto_extract import (
    AutoExtractJob,
    ConversationMessage,
    ExtractedCellCandidate,
    compute_content_hash,
    maybe_schedule_auto_extract,
    reset_auto_extract_coordinator,
    run_auto_extract,
)
from contextunity.router.cortex.memory.policy import policy_filter_candidate

from .memory.auto_extract_test_support import (
    RecordingBrainClient,
    _conversation_ref,
    _fixture_extractor,
    _job_from_conversation,
    _policy_from_config,
    _state_with_token,
)

pytest_plugins = ("cortex.memory.auto_extract_fixtures",)


@pytest.mark.asyncio
async def test_model_auto_extract_uses_forbidden_guidance_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.core.sdk.agentic_guidance import InvocationOrigin

    from contextunity.router.cortex.compiler.node_executors import llm_invocation
    from contextunity.router.cortex.memory.auto_extract_extraction import extract_candidates
    from contextunity.router.modules.models import model_registry
    from contextunity.router.modules.models.base import BaseLLM
    from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
    from contextunity.router.modules.models.types import (
        ModelRequest,
        ModelResponse,
        ProviderInfo,
    )

    captured: dict[str, ModelInvocationContext] = {}

    async def fake_generate(
        llm: BaseLLM,
        request: ModelRequest,
        config: object,
        **kwargs: object,
    ) -> ModelResponse:
        _ = llm, request, config
        invocation_context = kwargs.get("invocation_context")
        assert isinstance(invocation_context, ModelInvocationContext)
        captured["context"] = invocation_context
        return ModelResponse(
            text='{"facts": []}',
            raw_provider=ProviderInfo(
                provider="fake",
                model_name="extractor",
                model_key="fake/extractor",
            ),
        )

    monkeypatch.setattr(model_registry, "create_llm", lambda *args, **kwargs: object())
    monkeypatch.setattr(llm_invocation, "generate_with_node_privacy", fake_generate)

    candidates = await extract_candidates(
        [ConversationMessage(role="user", content="Remember dark mode")],
        model_id="fake/extractor",
        tenant_id="tenant-a",
        user_id="user-a",
        conversation_record_ref=_conversation_ref("record-a", tenant_id="tenant-a"),
    )

    assert candidates == []
    assert captured["context"].origin is InvocationOrigin.AUTO_EXTRACT


@pytest.mark.asyncio
async def test_pii_candidate_rejected_before_write(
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
                        cell_kind="fact",
                        content="Contact me at test@example.com",
                    ),
                    source_conversation_record_refs=[job.conversation_record_ref],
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
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_brain_unavailable_writes_dlq_user_path_unblocked(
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
        brain = RecordingBrainClient(fail_upsert=True)

        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=_policy_from_config(enabled_config),
            brain_client=brain,
            extractor=_fixture_extractor,
        )
        assert result["accepted"] == 0
        assert result["failed"] is True
        assert result["reason"] == "braincell_write_failed"
        dlq_text = Path(enabled_config.memory.dlq0_path).read_text(encoding="utf-8")
        assert "braincell_write_failed" in dlq_text
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_enqueue_failure_preserves_successful_extraction(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
) -> None:
    """A post-upsert enqueue fault must not turn the extraction into a failure."""
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        job = _job_from_conversation(conv)
        assert job is not None
        brain = RecordingBrainClient(fail_enqueue=True)

        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=_policy_from_config(enabled_config),
            brain_client=brain,
            extractor=_fixture_extractor,
        )

        assert result["accepted"] >= 1
        assert brain.upserts
        dlq_text = Path(enabled_config.memory.dlq0_path).read_text(encoding="utf-8")
        assert "embedding_enqueue_failed" in dlq_text
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


def test_multi_tenant_token_fails_closed_on_schedule(
    enabled_config: RouterConfig,
    phase3_fixtures: JsonDict,
    monkeypatch: pytest.MonkeyPatch,
):
    """Must not guess tenant from allowed_tenants list order."""
    multi_token = TokenBuilder().mint_root(
        user_ctx={},
        user_id="user-1",
        permissions=["brain:write"],
        ttl_s=3600,
        allowed_tenants=["acme_backend", "commerce-pim"],
    )
    import contextunity.router.cortex.memory.auto_extract as runtime

    scheduled: list[object] = []

    def _capture_schedule(coro: object) -> None:
        scheduled.append(coro)
        close = getattr(coro, "close", None)
        if callable(close):
            close()

    monkeypatch.setattr(runtime, "_schedule_background", _capture_schedule)
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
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
        maybe_schedule_auto_extract(state=state, conversation_record_ref=_conversation_ref("ep-1"))
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()

    assert scheduled == []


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
    reset_auto_extract_coordinator()
    try:
        conv = phase3_fixtures["conversations"]["acme_backend"][0]
        job = _job_from_conversation(conv)
        assert job is not None
        graph_run_id = uuid4()
        job = AutoExtractJob(
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            session_id=job.session_id,
            graph_run_id=graph_run_id,
            conversation_record_ref=_conversation_ref(
                job.conversation_record_id,
                tenant_id=job.tenant_id,
                graph_run_id=str(graph_run_id),
            ),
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
            extractor=_fixture_extractor,
        )
        assert result["accepted"] >= 1
        metadata = brain.upserts[0].get("metadata")
        assert isinstance(metadata, dict)
        assert metadata.get("graph_run_id") == str(graph_run_id)
        assert metadata.get("synapse_evidence") == ["synapse-42"]
        assert "embedding_status" not in metadata
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_doc_tenant_never_written(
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
        job = AutoExtractJob(
            tenant_id="_doc",
            user_id=job.user_id,
            session_id=job.session_id,
            graph_run_id=job.graph_run_id,
            conversation_record_ref=_conversation_ref(job.conversation_record_id, tenant_id="_doc"),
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
        assert result["reason"] == "reserved_tenant_forbidden"
        assert brain.upserts == []
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()
