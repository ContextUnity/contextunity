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

from contextunity.router.core.config import (
    AgenticGuidanceSettings,
    RouterConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    create_agentic_guidance_policy,
    default_agentic_guidance_release,
    resolve_agentic_guidance_release,
)


def test_signed_release_classifies_all_origins_into_required_or_forbidden_modes() -> None:
    release = default_agentic_guidance_release()
    policy = AgenticGuidancePolicy(release)

    assert isinstance(release.envelope(), AgenticGuidanceEnvelope)
    assert release.artifact_content not in repr(release)
    purposes = dict(release.origin_purposes)
    assert purposes == {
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
    assert len(purposes) == len(InvocationOrigin) == 20

    for origin, purpose in purposes.items():
        evidence = policy.resolve(origin)
        expected_mode = (
            AgenticGuidanceMode.REQUIRED
            if purpose
            in {
                InvocationPurpose.AGENTIC_PLANNING,
                InvocationPurpose.AGENTIC_REASONING,
                InvocationPurpose.AGENTIC_EXECUTION,
            }
            else AgenticGuidanceMode.FORBIDDEN
        )
        assert evidence.purpose is purpose
        assert evidence.mode is expected_mode
        assert evidence.outcome == (
            "applied_once" if expected_mode is AgenticGuidanceMode.REQUIRED else "not_applicable"
        )
        assert (evidence.descriptor is not None) is (expected_mode is AgenticGuidanceMode.REQUIRED)

    assert (
        policy.resolve(InvocationOrigin.PLATFORM_REVIEW_CONTENT).mode
        is AgenticGuidanceMode.FORBIDDEN
    )
    assert policy.resolve(InvocationOrigin.CLI_MODEL_PROBE).mode is AgenticGuidanceMode.FORBIDDEN
    assert InvocationPurpose.EVALUATION not in purposes.values()


def test_signed_release_rejects_content_policy_signature_and_registry_tamper() -> None:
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

    tampered_registry = (*release.origin_purposes[:-1], release.origin_purposes[0])
    with pytest.raises(ValidationError, match="classify every"):
        release.model_validate(
            {**release.model_dump(mode="python"), "origin_purposes": tampered_registry}
        )

    with pytest.raises(ValidationError, match="frozen"):
        release.release_id = "2026.07.0"


def test_release_factory_resolves_current_lkg_and_configured_releases_only() -> None:
    current = default_agentic_guidance_release()
    lkg = resolve_agentic_guidance_release("2026.07.0")

    assert current.release_id == "2026.07.1"
    assert lkg.release_id == "2026.07.0"
    assert lkg.artifact_digest != current.artifact_digest
    assert (
        AgenticGuidancePolicy(lkg).resolve(InvocationOrigin.COMPILED_AGENT).outcome
        == "applied_once"
    )

    with pytest.raises(ValueError, match="unknown agentic guidance release"):
        resolve_agentic_guidance_release("2026.99.0")
    with pytest.raises(ValidationError, match="unknown agentic guidance release"):
        AgenticGuidanceSettings(release_id="2026.99.0")

    set_core_config(
        RouterConfig(agentic_guidance=AgenticGuidanceSettings(release_id=lkg.release_id))
    )
    try:
        configured = create_agentic_guidance_policy()
        assert configured.resolve(InvocationOrigin.GRAPH_LLM_NODE).descriptor == lkg.descriptor()
    finally:
        reset_core_config()


def test_public_invocation_context_is_closed_to_caller_classification_and_mutation() -> None:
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
        context.origin = InvocationOrigin.NER_EXTRACTION


def test_policy_composes_required_guidance_once_and_rejects_injection() -> None:
    release = default_agentic_guidance_release()
    policy = AgenticGuidancePolicy(release)
    required = policy.resolve(InvocationOrigin.GRAPH_LLM_NODE)
    forbidden = policy.resolve(InvocationOrigin.PLATFORM_INTENT)

    composed = policy.apply(system="project prompt", evidence=required)
    assert composed is not None
    assert composed == f"{release.artifact_content}\n\nproject prompt"
    assert composed.count(release.artifact_content) == 1
    assert policy.apply(system=None, evidence=required) == release.artifact_content
    assert policy.apply(system="", evidence=required) == release.artifact_content
    assert policy.apply(system="project prompt", evidence=forbidden) == "project prompt"

    missing_descriptor = required.model_copy(update={"descriptor": None})
    with pytest.raises(ValueError, match="has no descriptor"):
        policy.apply(system="project prompt", evidence=missing_descriptor)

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


pytestmark = pytest.mark.ordinary
