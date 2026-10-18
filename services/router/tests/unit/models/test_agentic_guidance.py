"""Focused policy tests for release-bound agentic guidance."""

from __future__ import annotations

import pytest
from contextunity.core.sdk.agentic_guidance import InvocationOrigin

from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
    resolve_agentic_guidance_release,
)


def test_policy_rejects_required_evidence_from_another_signed_release() -> None:
    active_policy = AgenticGuidancePolicy(default_agentic_guidance_release())
    old_release_policy = AgenticGuidancePolicy(resolve_agentic_guidance_release("2026.07.0"))
    evidence = old_release_policy.resolve(InvocationOrigin.COMPILED_AGENT)

    with pytest.raises(ValueError, match="evidence does not match the active guidance release"):
        active_policy.apply(system="project prompt", evidence=evidence)


pytestmark = pytest.mark.ordinary
