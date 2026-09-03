from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import JsonDict, is_json_dict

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

from .memory.auto_extract_runtime_test_support import RecordingAutoExtractRuntime
from .memory.auto_extract_test_support import (
    RecordingBrainClient,
    auto_extract_state,
    conversation_ref,
    fixture_extractor,
    fixture_job,
    policy_from_config,
)

pytest_plugins = ("tests.unit.cortex.memory.auto_extract_fixtures",)


@pytest.mark.asyncio
async def test_pii_candidate_rejected_before_write(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
) -> None:
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        job = fixture_job(phase3_fixtures)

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
        runtime = RecordingAutoExtractRuntime()
        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=policy_from_config(enabled_config),
            brain_client=brain,
            extractor=pii_extractor,
            emit_terminal_event=runtime.ports().emit_terminal_event,
        )
        assert result["accepted"] == 0
        assert brain.upserts == []
        dlq_text = Path(enabled_config.memory.dlq0_path).read_text(encoding="utf-8")
        assert "policy_rejection" in dlq_text
        assert "policy_rejection" in [kind for kind, _ in runtime.terminal_events]
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_brain_unavailable_writes_dlq_user_path_unblocked(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
) -> None:
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        job = fixture_job(phase3_fixtures)
        brain = RecordingBrainClient(fail_upsert=True)
        runtime = RecordingAutoExtractRuntime()

        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=policy_from_config(enabled_config),
            brain_client=brain,
            extractor=fixture_extractor,
            emit_terminal_event=runtime.ports().emit_terminal_event,
        )
        assert result["accepted"] == 0
        assert result.get("failed") is True
        assert result.get("reason") == "braincell_write_failed"
        dlq_text = Path(enabled_config.memory.dlq0_path).read_text(encoding="utf-8")
        assert "braincell_write_failed" in dlq_text
        assert runtime.terminal_events[-1][0] == "braincell_write_failed"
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
        job = fixture_job(phase3_fixtures)
        brain = RecordingBrainClient(fail_enqueue=True)
        runtime = RecordingAutoExtractRuntime()

        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=policy_from_config(enabled_config),
            brain_client=brain,
            extractor=fixture_extractor,
            emit_terminal_event=runtime.ports().emit_terminal_event,
        )

        assert result["accepted"] >= 1
        assert brain.upserts
        dlq_text = Path(enabled_config.memory.dlq0_path).read_text(encoding="utf-8")
        assert "embedding_enqueue_failed" in dlq_text
        assert "embedding_enqueue_failed" in [kind for kind, _ in runtime.terminal_events]
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_malformed_model_response_is_terminal_extraction_failure(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    phase3_fixtures: JsonDict,
) -> None:
    """The production run boundary records an invalid model response as terminal failure."""
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        job = fixture_job(phase3_fixtures)
        runtime = RecordingAutoExtractRuntime()

        async def malformed_model_response(
            messages: list[ConversationMessage], *, model_id: str
        ) -> list[ExtractedCellCandidate]:
            del messages, model_id
            raise ValueError("auto_extract model returned an invalid response")

        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=policy_from_config(enabled_config),
            brain_client=RecordingBrainClient(),
            extractor=malformed_model_response,
            emit_terminal_event=runtime.ports().emit_terminal_event,
        )

        assert result.get("failed") is True
        assert runtime.terminal_events[-1][0] == "auto_extract_failed"
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_multi_tenant_token_fails_closed_on_schedule(
    enabled_config: RouterConfig,
) -> None:
    """The public scheduler rejects ambiguous tenant authority without a DLQ write."""
    multi_token = TokenBuilder().mint_root(
        user_ctx={},
        user_id="user-1",
        permissions=["brain:write"],
        ttl_s=3600,
        allowed_tenants=["acme_backend", "commerce-pim"],
    )

    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        maybe_schedule_auto_extract(
            state=auto_extract_state(
                multi_token,
                [ConversationMessage(role="user", content="Remember dark mode")],
                session_id="multi-tenant",
            ),
            conversation_record_ref=conversation_ref("multi-tenant"),
        )
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()

    assert not Path(enabled_config.memory.dlq0_path).exists()


@pytest.mark.asyncio
async def test_cross_tenant_source_refs_rejected(
    enabled_config: RouterConfig,
    access_token: ContextToken,
) -> None:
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
) -> None:
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        job = fixture_job(phase3_fixtures)
        graph_run_id = uuid4()
        job = AutoExtractJob(
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            session_id=job.session_id,
            graph_run_id=graph_run_id,
            conversation_record_ref=conversation_ref(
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
            policy=policy_from_config(enabled_config),
            brain_client=brain,
            extractor=fixture_extractor,
        )
        assert result["accepted"] >= 1
        metadata = brain.upserts[0].get("metadata")
        assert is_json_dict(metadata)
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
) -> None:
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        job = fixture_job(phase3_fixtures)
        job = AutoExtractJob(
            tenant_id="_doc",
            user_id=job.user_id,
            session_id=job.session_id,
            graph_run_id=job.graph_run_id,
            conversation_record_ref=conversation_ref(job.conversation_record_id, tenant_id="_doc"),
            messages=job.messages,
            conversation_hash=job.conversation_hash,
        )
        brain = RecordingBrainClient()
        result = await run_auto_extract(
            job,
            access_token=access_token,
            policy=policy_from_config(enabled_config),
            brain_client=brain,
        )
        assert result.get("reason") == "reserved_tenant_forbidden"
        assert brain.upserts == []
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


pytestmark = pytest.mark.ordinary
