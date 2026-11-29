"""Unit tests for manifest template build request construction."""

from copy import deepcopy
from typing import Never

import pytest
from contextunity.core.exceptions import ConfigurationError

from contextunity.router.core import registry
from contextunity.router.core.registry import Registry
from contextunity.router.cortex.compiler import builder
from contextunity.router.cortex.compiler.types import ProjectManifest, TemplateBuildOverrides
from contextunity.router.cortex.types import RunnableGraphFactory
from contextunity.router.modules.models.pricing import get_default_model
from contextunity.router.service import graph_registration
from contextunity.router.service.manifest_template_registration import (
    ManifestTemplateBuildRequest,
    build_manifest_template_request,
)
from contextunity.router.service.payloads import GraphEntry


def test_build_manifest_template_request_normalizes_ingress_and_runtime() -> None:
    """The adapter returns the compiler request without folding runtime into config."""
    graph = GraphEntry.model_validate(
        {
            "name": "my_gardener",
            "template": "yaml:gardener",
            "config": {"services": {"brain": {"enabled": True}}},
            "runtime": {"timeout": 30},
            "overrides": {"classify": {"model": get_default_model(tier="fast")}},
        }
    )

    request = build_manifest_template_request(graph)

    expected_overrides: TemplateBuildOverrides = {
        "classify": {"model": get_default_model(tier="fast")}
    }
    assert request == ManifestTemplateBuildRequest(
        overrides=expected_overrides,
        config={
            "config": {"services": {"brain": {"enabled": True}}},
            "services": {"brain": {"enabled": True}},
            "timeout": 30,
        },
    )


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"classify": {}}, id="empty"),
        pytest.param({"classify": {"name": "renamed"}}, id="unsafe-name"),
        pytest.param({"classify": {"response_format": "yaml"}}, id="invalid-response-format"),
        pytest.param({"classify": {"type": "custom"}}, id="invalid-node-type"),
    ],
)
def test_public_registration_rejects_invalid_overrides_without_mutation(
    monkeypatch: pytest.MonkeyPatch,
    overrides: dict[str, dict[str, object]],
) -> None:
    """Ingress rejects invalid overrides before the compiler or registry can mutate."""
    original_overrides = deepcopy(overrides)
    compiler_requests: list[tuple[str, TemplateBuildOverrides, ProjectManifest | None]] = []

    def compiler_must_not_run(
        *,
        template_name: str,
        overrides: TemplateBuildOverrides,
        config: ProjectManifest | None,
    ) -> Never:
        compiler_requests.append((template_name, overrides, config))
        raise AssertionError("invalid overrides must fail before template compilation")

    isolated_registry: Registry[RunnableGraphFactory] = Registry(name="test-graphs")
    monkeypatch.setattr(registry, "graph_registry", isolated_registry)
    monkeypatch.setattr(builder, "build_from_template", compiler_must_not_run)
    graph = GraphEntry.model_validate(
        {"name": "invalid", "template": "yaml:gardener", "overrides": overrides}
    )

    with pytest.raises(ConfigurationError):
        graph_registration.register_graph_for_project("test_project", graph)

    assert overrides == original_overrides
    assert isolated_registry.list_keys() == []
    assert compiler_requests == []


pytestmark = pytest.mark.ordinary
