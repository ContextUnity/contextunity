"""Public graph-registration contracts for YAML templates."""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError, fields

import pytest
from contextunity.core.exceptions import ConfigurationError
from pydantic import ValidationError

from contextunity.router.core.registry import Registry
from contextunity.router.cortex.compiler.metadata import CompiledNodeMetadataCollector
from contextunity.router.cortex.types import CortexGraph, RunnableGraphFactory
from contextunity.router.modules.models.pricing import get_default_model
from contextunity.router.service import graph_registration
from contextunity.router.service.graph_registration_runtime import RegisteredGraphFactory
from contextunity.router.service.payloads import GraphEntry


@pytest.fixture
def graph_registry(monkeypatch: pytest.MonkeyPatch) -> Registry[RunnableGraphFactory]:
    """Install an isolated real registry at the public registry boundary."""
    from contextunity.router.core import registry

    isolated_registry: Registry[RunnableGraphFactory] = Registry(name="test-graphs")
    monkeypatch.setattr(registry, "graph_registry", isolated_registry)
    return isolated_registry


def test_yaml_template_normalizes_runtime_and_preserves_override_output(
    graph_registry: Registry[RunnableGraphFactory],
) -> None:
    """Public registration preserves nested overrides through the real compiler."""
    provider_config = {"routing": {"region": "eu"}}
    nested_override: dict[str, object] = {
        "temperature": 0.125,
        "provider_config": provider_config,
    }
    model_override = get_default_model(tier="fast")
    graph = GraphEntry.model_validate(
        {
            "name": "my_rag",
            "template": "yaml:retrieval_augmented",
            "config": {"services": {"brain": {"enabled": True}}},
            "runtime": {"timeout": 30},
            "overrides": {
                "detect_intent": {
                    "model": model_override,
                    "config": nested_override,
                }
            },
        }
    )
    assert graph.overrides is not None
    registered_name = graph_registration.register_graph_for_project("test_project", graph)
    factory = graph_registry.get(registered_name)

    assert registered_name == "project:test_project:my_rag"
    assert graph_registry.list_keys() == [registered_name]
    assert isinstance(factory, RegisteredGraphFactory)
    assert factory.build() is not None
    assert factory.metadata.source == "template"
    assert factory.metadata.template_name == "retrieval_augmented"
    assert factory.metadata.overrides[0].node_name == "detect_intent"
    assert json.loads(factory.metadata.overrides[0].values_json) == {
        "config": nested_override,
        "model": model_override,
    }
    compiled_node = next(
        node for node in factory.metadata.compiled_nodes if node.name == "detect_intent"
    )
    provider_config["routing"]["region"] = "us"
    nested_override["temperature"] = 0.9
    with pytest.raises(FrozenInstanceError):
        setattr(factory.metadata, "template_name", "other")
    assert all(
        not callable(getattr(factory.metadata, field.name)) for field in fields(factory.metadata)
    )
    assert all(not callable(getattr(compiled_node, field.name)) for field in fields(compiled_node))
    assert json.loads(factory.metadata.overrides[0].values_json) == {
        "config": {
            "provider_config": {"routing": {"region": "eu"}},
            "temperature": 0.125,
        },
        "model": model_override,
    }
    assert compiled_node.model == model_override
    assert json.loads(compiled_node.config_json)["provider_config"] == {
        "routing": {"region": "eu"},
    }


def test_secure_attachment_failure_leaves_metadata_and_registry_unpublished(
    graph_registry: Registry[RunnableGraphFactory],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A secure-node attachment failure cannot publish partial metadata or a registry factory."""
    from contextunity.router.service import graph_registration_runtime

    collectors: list[CompiledNodeMetadataCollector] = []

    class CapturingCollector(CompiledNodeMetadataCollector):
        """Expose the runtime collector solely to verify failure atomicity."""

        def __init__(self) -> None:
            super().__init__()
            collectors.append(self)

    def fail_secure_attachment(*_args: object, **_kwargs: object) -> object:
        """Simulate the graph boundary rejecting the already-secured executor."""
        raise RuntimeError("secure node attachment failed")

    monkeypatch.setattr(
        graph_registration_runtime, "CompiledNodeMetadataCollector", CapturingCollector
    )
    monkeypatch.setattr(CortexGraph, "add_node", fail_secure_attachment)
    graph = GraphEntry.model_validate({"name": "broken", "template": "yaml:retrieval_augmented"})

    with pytest.raises(RuntimeError, match="secure node attachment failed"):
        graph_registration.register_graph_for_project("test_project", graph)

    assert len(collectors) == 1
    assert collectors[0].freeze() == ()
    assert graph_registry.list_keys() == []


def test_registry_consumer_resolves_registered_graph_factory(
    graph_registry: Registry[RunnableGraphFactory],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pre-existing execution resolver accepts the metadata-bearing factory unchanged."""
    from contextunity.router.service.mixins.execution import helpers as execution_helpers

    monkeypatch.setattr(execution_helpers, "graph_registry", graph_registry)
    registered_name = graph_registration.register_graph_for_project(
        "test_project",
        GraphEntry.model_validate({"name": "consumer", "template": "yaml:retrieval_augmented"}),
    )
    factory = graph_registry.get(registered_name)

    resolved = execution_helpers.resolve_graph(registered_name, "tenant", {})

    assert resolved.name == registered_name
    assert resolved.graph is factory.build()


def test_retrieval_augmented_sql_source_requires_sql_execute(
    graph_registry: Registry[RunnableGraphFactory],
) -> None:
    """SQL retrieval fails closed until the required federated tool exists."""
    graph = GraphEntry.model_validate(
        {
            "name": "my_rag",
            "template": "yaml:retrieval_augmented",
            "config": {"data_sources": [{"type": "sql", "binding": "default_sql"}]},
        }
    )

    with pytest.raises(ConfigurationError, match="sql_execute"):
        graph_registration.register_graph_for_project("test_project", graph)

    assert graph_registry.list_keys() == []


def test_missing_yaml_template_leaves_registry_unmodified(
    graph_registry: Registry[RunnableGraphFactory],
) -> None:
    """A missing YAML template raises ConfigurationError before registry mutation."""
    graph = GraphEntry.model_validate(
        {"name": "bad_graph", "template": "yaml:nonexistent_template"}
    )

    with pytest.raises(ConfigurationError, match="nonexistent_template"):
        graph_registration.register_graph_for_project("test_project", graph)

    assert graph_registry.list_keys() == []


def test_graph_entry_rejects_non_yaml_template_at_manifest_ingress() -> None:
    """Manifest ingress rejects a template source outside the public YAML grammar."""
    with pytest.raises(ValidationError, match="yaml:<template_name>"):
        GraphEntry.model_validate({"name": "bad", "template": "totally_unknown"})


@pytest.mark.parametrize(
    "overrides",
    [
        {"generate": {"response_format": "yaml"}},
        {"generate": {"name": "renamed"}},
        {"generate": {"response_format": 3}},
        {"generate": {}},
        pytest.param({"generate": {"type": "custom"}}, id="invalid-node-type"),
    ],
)
def test_manifest_override_rejection_leaves_registry_unchanged(
    graph_registry: Registry[RunnableGraphFactory],
    overrides: dict[str, dict[str, object]],
) -> None:
    """Public manifest ingress rejects every malformed override before compilation."""
    graph = GraphEntry.model_validate(
        {"name": "bad", "template": "yaml:retrieval_augmented", "overrides": overrides}
    )

    with pytest.raises(ConfigurationError):
        graph_registration.register_graph_for_project("test_project", graph)

    assert graph_registry.list_keys() == []


def test_compiler_rejects_exact_override_without_registry_mutation(
    graph_registry: Registry[RunnableGraphFactory],
) -> None:
    """The public registration/compiler path preserves the exact override map."""
    graph = GraphEntry.model_validate(
        {
            "name": "broken",
            "template": "yaml:retrieval_augmented",
            "overrides": {"phantom_node": {"model": "bad"}},
        }
    )

    with pytest.raises(ConfigurationError, match="phantom_node"):
        graph_registration.register_graph_for_project("test_project", graph)

    assert graph_registry.list_keys() == []


def test_deregister_project_graphs_removes_each_unique_graph(
    graph_registry: Registry[RunnableGraphFactory],
) -> None:
    """Public deregistration removes every graph registered through its public seam."""
    matcher = graph_registration.register_graph_for_project(
        "test_project",
        GraphEntry.model_validate({"name": "matcher", "template": "yaml:retrieval_augmented"}),
    )
    chat = graph_registration.register_graph_for_project(
        "test_project",
        GraphEntry.model_validate({"name": "chat", "template": "yaml:retrieval_augmented"}),
    )
    project_graphs = {
        "test_project": {
            "default": matcher,
            "matcher": matcher,
            "chat": chat,
        }
    }

    deregistered = graph_registration.deregister_project_graphs(
        project_tools={},
        project_graphs=project_graphs,
        project_router_callbacks={},
        project_id="test_project",
    )

    assert graph_registry.list_keys() == []
    assert project_graphs == {}
    assert set(deregistered) == {
        f"graph:{matcher}",
        f"graph:{chat}",
    }


pytestmark = pytest.mark.ordinary
