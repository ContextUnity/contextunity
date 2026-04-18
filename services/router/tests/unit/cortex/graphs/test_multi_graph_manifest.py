"""Test the multi-graph manifest structures and validations (Phase 8).

Defines contracts for GraphEntry, FederatedToolBinding,
and compile-time validation of federated tool bindings.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError

from contextunity.router.service.payloads import (
    FederatedToolBinding,
    GraphEntry,
    RegisterManifestPayload,
)


def test_federated_tool_binding_requires_handler():
    """8.3: Federated tool binding must specify a handler."""
    with pytest.raises(ValidationError):
        FederatedToolBinding()

    binding = FederatedToolBinding(handler="commerce.export")
    assert binding.handler == "commerce.export"


def test_graph_entry_schema():
    """8.2: GraphEntry supports template, overrides, and federated_tools."""
    entry = GraphEntry(
        template="yaml:gardener",
        overrides={"defaults": {"model": "openai/gpt-4o"}},
        federated_tools={"export_products": {"handler": "commerce.export"}},
    )
    assert entry.template == "yaml:gardener"
    assert entry.overrides["defaults"]["model"] == "openai/gpt-4o"
    assert "export_products" in entry.federated_tools
    assert entry.federated_tools["export_products"].handler == "commerce.export"


def test_graph_entry_defaults():
    """8.2: GraphEntry has sensible defaults."""
    entry = GraphEntry(template="custom")
    assert entry.overrides is None
    assert entry.federated_tools == {}


def test_manifest_payload_graph_structures():
    """RegisterManifestPayload accepts single-graph and multi-graph bundles."""
    # Single graph (legacy)
    payload_single = RegisterManifestPayload(
        bundle={"graph": {"id": "my_rag", "template": "yaml:retrieval_augmented"}}
    )
    assert payload_single.bundle["graph"]["id"] == "my_rag"

    # Multi graphs (new)
    payload_multi = RegisterManifestPayload(
        bundle={
            "default_graph": "my_rag",
            "graph": {
                "my_rag": {"template": "yaml:retrieval_augmented"},
                "gardener": {
                    "template": "yaml:gardener",
                    "federated_tools": {"export": {"handler": "export_fn"}},
                },
            },
        }
    )
    assert "graph" in payload_multi.bundle
    assert "gardener" in payload_multi.bundle["graph"]


@pytest.fixture
def registration_mixin():
    from contextunity.router.service.mixins.registration import RegistrationMixin

    mixin = RegistrationMixin.__new__(RegistrationMixin)
    mixin._project_graphs = {}
    mixin._project_configs = {}
    mixin._project_tools = {}
    mixin._stream_secrets = {}

    import threading

    mixin._stream_secrets_lock = threading.Lock()

    # Mock to avoid async auth dependencies
    mixin._check_manifest_hash = MagicMock(return_value=False)
    mixin._persist_registration = AsyncMock()
    mixin._save_manifest_hash = MagicMock()
    return mixin


@patch("contextunity.router.cortex.graphs.compiler.builder.build_custom_graph")
@patch("contextunity.router.service.mixins.registration._get_verified_registration_auth_context")
@patch("contextunity.core.authz.authorize")
@patch("contextunity.core.discovery.verify_project_owner")
@patch("contextunity.core.discovery.register_project")
@patch("contextunity.router.core.registry.graph_registry")
@patch("contextunity.router.service.mixins.registration.parse_unit")
@pytest.mark.asyncio
async def test_register_manifest_multi_graph(
    mock_parse_unit,
    mock_graph_register,
    mock_reg_proj,
    mock_verify,
    mock_authz,
    mock_get_ctx,
    mock_build,
    registration_mixin,
):
    """8.8 + 8.9: RegisterManifest iterates through 'graphs' map and registers all."""
    # Setup mocks
    mock_verify.return_value = True
    mock_authz.return_value = MagicMock(denied=False)

    request = MagicMock()
    import uuid

    from contextunity.core.sdk.models import SecurityScopes

    mock_unit = MagicMock()
    mock_unit.trace_id = uuid.uuid4()
    mock_unit.security = SecurityScopes()

    request = MagicMock()
    mock_parse_unit.return_value = mock_unit

    request.payload = {
        "bundle": {
            "project_id": "multi_project",
            "default_graph": "matcher",
            "graph": {
                "matcher": {"template": "custom", "overrides": {}},
                "gardener": {"template": "custom", "overrides": {}},
            },
        }
    }
    mock_unit.payload = request.payload
    mock_parse_unit.return_value = mock_unit

    response = await registration_mixin.RegisterManifest(request, MagicMock())

    # Verification
    assert response is not None

    # Registry should be called twice, for project:multi_project:matcher and :gardener
    assert mock_graph_register.register.call_count == 2
    calls = mock_graph_register.register.call_args_list
    registered_names = [call[0][0] for call in calls]

    assert "project:multi_project:matcher" in registered_names
    assert "project:multi_project:gardener" in registered_names

    # Internal state holds dictionary of graphs for resolution
    assert "multi_project" in registration_mixin._project_graphs
    project_map = registration_mixin._project_graphs["multi_project"]

    # Should resolve default as fallback
    assert project_map["default"] == "project:multi_project:matcher"
    assert project_map["matcher"] == "project:multi_project:matcher"
    assert project_map["gardener"] == "project:multi_project:gardener"


def test_graph_entry_rejects_extra_fields():
    """8.1: GraphEntry with extra='forbid' rejects unknown fields."""
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        GraphEntry(
            template="yaml:gardener",
            unknown_field="x",  # not a valid GraphEntry field
        )


def test_federated_tool_binding_rejects_extra():
    """8.2: FederatedToolBinding rejects unknown fields."""
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        FederatedToolBinding(handler="foo", secret="leak")


@patch("contextunity.router.cortex.graphs.compiler.template_loader.load_template")
def test_validate_federated_bindings_missing_tool(mock_load):
    """8.8: Registration rejects graph when template requires federated tool not declared in manifest."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.router.service.mixins.registration import (
        _validate_federated_bindings,
    )

    # Simulate template with 2 federated nodes
    mock_template = MagicMock()
    node_a = MagicMock()
    node_a.type = "federated"
    node_a.tool_binding = "export_products"
    node_b = MagicMock()
    node_b.type = "federated"
    node_b.tool_binding = "run_deterministic_pass"
    node_c = MagicMock()
    node_c.type = "platform"
    node_c.tool_binding = "router_classify"  # platform tool — should NOT require manifest
    mock_template.nodes = [node_a, node_b, node_c]
    mock_load.return_value = mock_template

    # Manifest only declares one of two required tools
    declared_tools = {
        "export_products": FederatedToolBinding(handler="commerce.export"),
    }

    with pytest.raises(ConfigurationError, match="run_deterministic_pass"):
        _validate_federated_bindings(
            template_name="gardener",
            federated_tools=declared_tools,
        )


@patch("contextunity.router.cortex.graphs.compiler.template_loader.load_template")
def test_validate_federated_bindings_success(mock_load):
    """8.8: Passes when all federated tool bindings are declared."""
    from contextunity.router.service.mixins.registration import (
        _validate_federated_bindings,
    )

    mock_template = MagicMock()
    node_a = MagicMock()
    node_a.type = "federated"
    node_a.tool_binding = "export_products"
    node_b = MagicMock()
    node_b.type = "platform"
    node_b.tool_binding = "router_classify"
    mock_template.nodes = [node_a, node_b]
    mock_load.return_value = mock_template

    declared_tools = {
        "export_products": FederatedToolBinding(handler="commerce.export"),
    }

    # Should not raise
    _validate_federated_bindings(
        template_name="gardener",
        federated_tools=declared_tools,
    )


@patch("contextunity.router.cortex.graphs.compiler.template_loader.load_template")
def test_graph_isolation_cross_graph_tools_rejected(mock_load):
    """8.9: Federated tool from graph A is not available in graph B.

    This validates the isolation property: when gardener declares
    'export_products', enricher's template requiring 'export_product_for_enrichment'
    should not silently pass — each graph validates independently.
    """
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.router.service.mixins.registration import (
        _validate_federated_bindings,
    )

    # Enricher template requires its own federated tool
    mock_template = MagicMock()
    node = MagicMock()
    node.type = "federated"
    node.tool_binding = "export_product_for_enrichment"
    mock_template.nodes = [node]
    mock_load.return_value = mock_template

    # But we pass gardener's tools (wrong graph's tools)
    gardener_tools = {
        "export_products": FederatedToolBinding(handler="commerce.gardener.export"),
    }

    with pytest.raises(ConfigurationError, match="export_product_for_enrichment"):
        _validate_federated_bindings(
            template_name="enricher",
            federated_tools=gardener_tools,
        )
