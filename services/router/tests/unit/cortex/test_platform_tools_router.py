"""Public seams for Router platform-tool registration and templates."""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.narrowing import as_json_dict
from contextunity.core.tokens import ContextToken
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, ConfigDict

from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
from contextunity.router.cortex.compiler.platform_registry import PlatformToolRegistry
from contextunity.router.cortex.compiler.platform_tools import register_all_platform_tools
from contextunity.router.cortex.compiler.platform_tools.extract import ExtractQueryConfig
from contextunity.router.cortex.compiler.template_loader import load_template, merge_overrides
from contextunity.router.cortex.types import GraphState, require_graph_state
from contextunity.router.modules.models.pricing import get_default_model


class RouterTestConfig(BaseModel):
    """Minimal strict schema for the public registry seam."""

    model_config = ConfigDict(extra="forbid", frozen=True)


async def router_test_executor(state: GraphState, config: BaseModel) -> dict[str, object]:
    """Exercise registry registration without a mock-shaped executor."""
    _ = state, config
    return {}


def router_token() -> ContextToken:
    """Construct the router capability through its public token API."""
    return ContextToken(
        token_id="router-platform-tools",
        user_id="router-test-user",
        allowed_tenants=("test_tenant",),
        permissions=("router:execute",),
    )


def router_state(query: str) -> GraphState:
    """Build the typed graph state consumed by the public platform node."""
    return require_graph_state(
        {
            "tenant_id": "test_tenant",
            "messages": [HumanMessage(content=query)],
            "metadata": {
                "project_id": "test_project",
                "project_config": {"project_id": "test_project"},
            },
            "dynamic": {},
            "__token__": router_token(),
        }
    )


def router_registry() -> PlatformToolRegistry:
    """Populate a fresh registry through the production registration seam."""
    registry = PlatformToolRegistry()
    register_all_platform_tools(registry)
    return registry


def rag_template():
    """Load the production RAG template through its parser boundary."""
    return load_template("retrieval_augmented")


def template_node(template_name: str):
    """Return a named template node, preserving a concise assertion seam."""
    return next(node for node in rag_template().nodes if node.name == template_name)


def test_router_prefix_registration_exposes_service_name() -> None:
    """The public registry accepts router bindings and exposes their service."""
    registry = PlatformToolRegistry()

    registry.register(
        binding="router_test_tool",
        executor=router_test_executor,
        config_schema=RouterTestConfig,
        required_scopes=["router:execute"],
    )

    registration = registry.get("router_test_tool")
    assert registry.has("router_test_tool")
    assert registration.service_prefix == "router"


def test_rag_registrations_have_expected_bindings_and_permissions() -> None:
    """The production registration table preserves RAG bindings and Brain access."""
    registry = router_registry()
    expected_rag = {
        "router_extract_query",
        "router_detect_intent",
        "router_retrieve",
        "router_ground",
        "router_generate",
        "router_reflect",
        "router_suggest",
        "router_no_results",
    }

    assert expected_rag <= set(registry.list_bindings())
    assert registry.get("router_retrieve").required_scopes == ["router:execute", "brain:read"]


def test_classifier_is_registered_as_a_typed_router_decision_tool() -> None:
    """The public platform binding enforces the direct-tool Router scope."""
    registration = router_registry().get("classify")

    assert registration.service_prefix == "router"
    assert registration.required_scopes == ["router:execute_tool"]


@pytest.mark.asyncio
async def test_extract_query_adapter() -> None:
    """The registered adapter extracts a normal human query."""
    result = (
        await router_registry()
        .get("router_extract_query")
        .executor(
            router_state("What is Python?"),
            ExtractQueryConfig(),
        )
    )

    dynamic = as_json_dict(result["dynamic"])
    assert dynamic["user_query"] == "What is Python?"
    assert dynamic["should_retrieve"] is True


@pytest.mark.asyncio
async def test_extract_query_empty_messages() -> None:
    """The registered adapter treats an empty transcript as no retrieval query."""
    result = (
        await router_registry()
        .get("router_extract_query")
        .executor(
            router_state(""),
            ExtractQueryConfig(),
        )
    )

    dynamic = as_json_dict(result["dynamic"])
    assert dynamic["user_query"] == ""
    assert dynamic["should_retrieve"] is False


@pytest.mark.asyncio
async def test_platform_node_direct_output_preserves_router_state_update() -> None:
    """A real router executor returns direct state fields without final-output wrapping."""
    executor = make_platform_node(
        {
            "name": "extract_query",
            "type": "tool",
            "tool_binding": "router_extract_query",
            "config": {"output_mode": "direct"},
        },
        {},
    )

    result = await executor(router_state("What is Python?"), {})

    dynamic = as_json_dict(result["dynamic"])
    assert dynamic["user_query"] == "What is Python?"
    assert result["_last_node"] == "extract_query"
    assert "final_output" not in result


@pytest.mark.asyncio
async def test_platform_node_default_output_wraps_router_state_update() -> None:
    """The same public router executor uses final-output wrapping by default."""
    executor = make_platform_node(
        {
            "name": "extract_query",
            "type": "tool",
            "tool_binding": "router_extract_query",
            "config": {},
        },
        {},
    )

    result = await executor(router_state("What is Python?"), {})

    final_output = as_json_dict(result["final_output"])
    dynamic = as_json_dict(final_output["dynamic"])
    assert dynamic["user_query"] == "What is Python?"
    assert result["_last_node"] == "extract_query"


def test_retrieval_template_parses_with_explicit_tool_bindings() -> None:
    """The template parser preserves its identity and explicit tool contracts."""
    template = rag_template()

    assert (template.name, template.version) == ("retrieval_augmented", "1.0")
    assert all(
        node.tool_binding is not None
        and node.tool_binding.startswith(("router_", "platform:", "federated:"))
        for node in template.nodes
    )


def test_model_swap_override() -> None:
    """A model override changes only the selected template node."""
    merged = merge_overrides(
        rag_template(),
        {"generate": {"model": get_default_model(tier="fast")}},
    )

    assert next(node for node in merged.nodes if node.name == "generate").model == (
        get_default_model(tier="fast")
    )
    assert template_node("extract_query").model is None


def test_retrieval_config_override() -> None:
    """A retrieval config override deep-merges without changing output routing."""
    merged = merge_overrides(
        rag_template(),
        {"retrieve": {"config": {"tool_config": {"top_k": 20, "rerank": False}}}},
    )
    retrieve = next(node for node in merged.nodes if node.name == "retrieve")

    assert retrieve.config.tool_config["top_k"] == 20
    assert retrieve.config.tool_config["rerank"] is False
    assert retrieve.config.output_mode == "direct"


def test_prompt_ref_override() -> None:
    """A prompt reference override updates the selected template node."""
    merged = merge_overrides(rag_template(), {"detect_intent": {"prompt_ref": "custom_intent_v2"}})

    assert (
        next(node for node in merged.nodes if node.name == "detect_intent").prompt_ref
        == "custom_intent_v2"
    )


def test_type_escalation_blocked() -> None:
    """Overrides cannot change a node type into a more privileged executor."""
    with pytest.raises(ConfigurationError, match="Cannot change node type"):
        merge_overrides(rag_template(), {"generate": {"type": "llm"}})


def test_phantom_node_blocked() -> None:
    """Overrides cannot create a node absent from the parsed template."""
    with pytest.raises(ConfigurationError, match="non-existent"):
        merge_overrides(rag_template(), {"phantom_node": {"model": "evil/model"}})


def test_unsafe_key_rejected() -> None:
    """Overrides reject node-identity mutation keys."""
    with pytest.raises(ConfigurationError, match="unsafe keys"):
        merge_overrides(rag_template(), {"generate": {"name": "evil_name"}})


def test_multiple_node_overrides() -> None:
    """Independent overrides can be applied to multiple known template nodes."""
    merged = merge_overrides(
        rag_template(),
        {
            "generate": {"model": get_default_model(tier="fast")},
            "retrieve": {"config": {"tool_config": {"top_k": 5}}},
            "reflect": {"model": get_default_model(tier="reasoning")},
        },
    )

    assert next(node for node in merged.nodes if node.name == "generate").model == (
        get_default_model(tier="fast")
    )
    assert (
        next(node for node in merged.nodes if node.name == "retrieve").config.tool_config["top_k"]
        == 5
    )
    assert next(node for node in merged.nodes if node.name == "reflect").model == get_default_model(
        tier="reasoning"
    )


def test_empty_overrides_returns_same_template() -> None:
    """Empty overrides preserve the parsed template object."""
    template = rag_template()

    assert merge_overrides(template, {}) == template


def test_tool_binding_override() -> None:
    """A known node may select a different explicit router tool binding."""
    merged = merge_overrides(
        rag_template(),
        {"retrieve": {"tool_binding": "router_custom_retrieve"}},
    )

    assert (
        next(node for node in merged.nodes if node.name == "retrieve").tool_binding
        == "router_custom_retrieve"
    )


pytestmark = pytest.mark.ordinary
