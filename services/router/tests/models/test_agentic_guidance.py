"""Agentic Ethos release, applicability, and apply-once contracts."""

from __future__ import annotations

import pytest
from contextunity.core.sdk.agentic_guidance import (
    AgenticGuidanceEnvelope,
    AgenticGuidanceMode,
    InvocationOrigin,
    InvocationPurpose,
)
from pydantic import ValidationError

from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
    resolve_agentic_guidance_release,
)


def test_release_classifies_every_origin_and_resolves_required_and_forbidden() -> None:
    release = default_agentic_guidance_release()
    policy = AgenticGuidancePolicy(release)

    assert isinstance(release.envelope(), AgenticGuidanceEnvelope)
    assert release.artifact_content not in repr(release)
    agentic = policy.resolve(InvocationOrigin.COMPILED_AGENT)
    extraction = policy.resolve(InvocationOrigin.NER_EXTRACTION)
    auto_extract = policy.resolve(InvocationOrigin.AUTO_EXTRACT)

    assert dict(release.origin_purposes) == {
        InvocationOrigin.GRAPH_LLM_NODE: InvocationPurpose.AGENTIC_REASONING,
        InvocationOrigin.COMPILED_AGENT: InvocationPurpose.AGENTIC_EXECUTION,
        InvocationOrigin.DISPATCHER_AGENT: InvocationPurpose.AGENTIC_EXECUTION,
        InvocationOrigin.PLATFORM_GENERATION: InvocationPurpose.AGENTIC_REASONING,
        InvocationOrigin.PLATFORM_CLASSIFY: InvocationPurpose.CLASSIFICATION,
        InvocationOrigin.PLATFORM_GENERATE_CONTENT: InvocationPurpose.AGENTIC_REASONING,
        InvocationOrigin.PLATFORM_REVIEW_CONTENT: InvocationPurpose.VERIFICATION,
        InvocationOrigin.PLATFORM_FILTER_CONTENT: InvocationPurpose.CLASSIFICATION,
        InvocationOrigin.PLATFORM_PLAN_CONTENT: InvocationPurpose.AGENTIC_PLANNING,
        InvocationOrigin.PLATFORM_MATCH_SEMANTIC: InvocationPurpose.CLASSIFICATION,
        InvocationOrigin.PLATFORM_SQL: InvocationPurpose.AGENTIC_REASONING,
        InvocationOrigin.PLATFORM_INTENT: InvocationPurpose.CLASSIFICATION,
        InvocationOrigin.PLATFORM_NO_RESULTS: InvocationPurpose.AGENTIC_REASONING,
        InvocationOrigin.PLATFORM_RLM: InvocationPurpose.AGENTIC_REASONING,
        InvocationOrigin.PLATFORM_SUGGEST: InvocationPurpose.STRUCTURED_EXTRACTION,
        InvocationOrigin.PLATFORM_SYNTHESIZER: InvocationPurpose.AGENTIC_REASONING,
        InvocationOrigin.NER_EXTRACTION: InvocationPurpose.STRUCTURED_EXTRACTION,
        InvocationOrigin.KEYPHRASE_EXTRACTION: InvocationPurpose.STRUCTURED_EXTRACTION,
        InvocationOrigin.AUTO_EXTRACT: InvocationPurpose.STRUCTURED_EXTRACTION,
        InvocationOrigin.CLI_MODEL_PROBE: InvocationPurpose.PROBE,
    }
    assert agentic.purpose is InvocationPurpose.AGENTIC_EXECUTION
    assert agentic.mode is AgenticGuidanceMode.REQUIRED
    assert agentic.outcome == "applied_once"
    assert agentic.descriptor is not None
    assert extraction.purpose is InvocationPurpose.STRUCTURED_EXTRACTION
    assert extraction.mode is AgenticGuidanceMode.FORBIDDEN
    assert extraction.outcome == "not_applicable"
    assert extraction.descriptor is None
    assert auto_extract.purpose is InvocationPurpose.STRUCTURED_EXTRACTION
    assert auto_extract.mode is AgenticGuidanceMode.FORBIDDEN


def test_release_rejects_content_policy_tamper_and_incomplete_origin_registry() -> None:
    release = default_agentic_guidance_release()

    with pytest.raises(ValidationError, match="envelope digest") as artifact_error:
        release.model_validate(
            {**release.model_dump(mode="python"), "artifact_content": "tampered"}
        )
    assert release.artifact_content not in str(artifact_error.value)

    missing_artifact = release.model_dump(mode="python")
    missing_artifact.pop("artifact_content")
    with pytest.raises(ValidationError, match="Field required"):
        release.model_validate(missing_artifact)

    with pytest.raises(ValidationError, match="policy digest"):
        release.model_validate({**release.model_dump(mode="python"), "policy_digest": "0" * 64})

    with pytest.raises(ValidationError, match="signature"):
        release.model_validate({**release.model_dump(mode="python"), "release_signature": "A" * 88})

    incomplete = release.origin_purposes[:-1]
    with pytest.raises(ValidationError, match="classify every"):
        release.model_validate({**release.model_dump(mode="python"), "origin_purposes": incomplete})


def test_explicit_lkg_rollback_resolves_an_independently_signed_release() -> None:
    current = default_agentic_guidance_release()
    lkg = resolve_agentic_guidance_release("2026.07.0")

    assert current.release_id == "2026.07.1"
    assert lkg.release_id == "2026.07.0"
    assert lkg.artifact_digest != current.artifact_digest
    assert (
        AgenticGuidancePolicy(lkg).resolve(InvocationOrigin.COMPILED_AGENT).outcome
        == "applied_once"
    )


def test_invocation_context_rejects_caller_classification_and_is_immutable() -> None:
    from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext

    for unregistered_origin in ("unknown", "router_architect_candidate", "provider_lora"):
        with pytest.raises(ValidationError, match="Input should be"):
            ModelInvocationContext.model_validate({"origin": unregistered_origin})

    with pytest.raises(ValidationError, match="Extra inputs"):
        ModelInvocationContext.model_validate(
            {
                "origin": "graph_llm_node",
                "purpose": "structured_extraction",
            }
        )

    context = ModelInvocationContext.graph_llm_node()
    with pytest.raises(ValidationError, match="frozen"):
        setattr(context, "origin", InvocationOrigin.NER_EXTRACTION)


def test_apply_is_exactly_once_and_forbidden_path_rejects_caller_injection() -> None:
    release = default_agentic_guidance_release()
    policy = AgenticGuidancePolicy(release)
    required = policy.resolve(InvocationOrigin.GRAPH_LLM_NODE)
    forbidden = policy.resolve(InvocationOrigin.PLATFORM_INTENT)

    composed = policy.apply(system="project prompt", evidence=required)
    assert composed == f"{release.artifact_content}\n\nproject prompt"
    assert composed.count(release.artifact_content) == 1
    assert policy.apply(system="project prompt", evidence=forbidden) == "project prompt"

    with pytest.raises(ValueError, match="already contains"):
        policy.apply(system=composed, evidence=required)
    with pytest.raises(ValueError, match="forbidden invocation"):
        policy.apply(system=release.artifact_content, evidence=forbidden)

    split = len(release.artifact_content) // 2
    fragmented = (
        release.artifact_content[:split],
        release.artifact_content[split:],
    )
    with pytest.raises(ValueError, match="already contains"):
        policy.apply(system=None, input_texts=fragmented, evidence=required)
    with pytest.raises(ValueError, match="forbidden invocation"):
        policy.apply(system=None, input_texts=fragmented, evidence=forbidden)
