"""Tests for IntrospectRegistrations RPC handler.

RED → GREEN → REFACTOR cycle.
Tests the IntrospectionMixin using the same DummyService pattern
established in test_registration_push.py.
"""

from unittest.mock import MagicMock, patch

import pytest

from contextunity.router.service.mixins.introspection import IntrospectionMixin


class DummyIntrospectionService(IntrospectionMixin):
    """Minimal service stub with in-memory state for testing."""

    def __init__(self):
        self._project_tools: dict[str, list[str]] = {}
        self._project_graphs: dict[str, dict[str, str]] = {}
        self._project_configs: dict[str, dict] = {}


@pytest.fixture
def populated_service() -> DummyIntrospectionService:
    """Service with one project registered (mirrors test_registration_push fixture)."""
    svc = DummyIntrospectionService()
    svc._project_tools["test_project"] = ["execute_test_sql"]
    svc._project_graphs["test_project"] = {
        "analytics": "project:test_project:analytics",
        "default": "project:test_project:analytics",
    }
    svc._project_configs["test_project"] = {
        "policy": {
            "models": {
                "llm": {
                    "default": "openai/gpt-5-mini",
                    "fallback": ["inception/mercury-2"],
                },
            },
            "langfuse": {"tracing_enabled": True},
        },
        "tools": [
            {"name": "execute_test_sql", "type": "sql", "description": "Execute SQL", "config": {}},
        ],
        "services": {
            "router": {"enabled": True},
            "brain": {"enabled": True},
            "zero": {"enabled": True, "pii_masking": True},
        },
        "graph": {
            "analytics": {
                "nodes": [
                    {
                        "name": "planner",
                        "type": "llm",
                        "model": "openai/gpt-5-mini",
                        "pii_masking": True,
                    },
                    {
                        "name": "executor",
                        "type": "tool",
                        "tool_binding": "federated:execute_test_sql",
                    },
                    {"name": "verifier", "type": "llm", "model": "inception/mercury-2"},
                ],
                "edges": [
                    {"from_node": "__start__", "to_node": "planner"},
                    {"from_node": "planner", "to_node": "executor"},
                    {"from_node": "executor", "to_node": "verifier"},
                    {
                        "from_node": "verifier",
                        "condition_key": "valid",
                        "condition_map": {"true": "__end__", "false": "planner"},
                    },
                ],
            }
        },
    }
    return svc


def _mock_unit(payload: dict | None = None):
    """Create a mock ContextUnit."""
    unit = MagicMock()
    unit.payload = payload or {}
    unit.trace_id = __import__("uuid").uuid4()
    from contextunity.core import SecurityScopes

    unit.security = SecurityScopes(read=["router:introspect"])
    return unit


@pytest.mark.asyncio
async def test_introspect_returns_all_projects(populated_service):
    """IntrospectRegistrations with no project_id returns all registered projects."""
    mock_unit = _mock_unit()

    with patch(
        "contextunity.router.service.mixins.introspection.parse_unit",
        return_value=mock_unit,
    ):
        response = await populated_service.IntrospectRegistrations(
            request=MagicMock(), context=MagicMock()
        )

    from google.protobuf.json_format import MessageToDict

    payload = MessageToDict(response.payload)
    assert "projects" in payload
    assert len(payload["projects"]) == 1
    assert payload["projects"][0]["project_id"] == "test_project"


@pytest.mark.asyncio
async def test_introspect_returns_specific_project(populated_service):
    """IntrospectRegistrations with project_id filter returns only that project."""
    mock_unit = _mock_unit(payload={"project_id": "test_project"})

    with patch(
        "contextunity.router.service.mixins.introspection.parse_unit",
        return_value=mock_unit,
    ):
        response = await populated_service.IntrospectRegistrations(
            request=MagicMock(), context=MagicMock()
        )

    from google.protobuf.json_format import MessageToDict

    payload = MessageToDict(response.payload)
    assert len(payload["projects"]) == 1
    assert payload["projects"][0]["project_id"] == "test_project"


@pytest.mark.asyncio
async def test_introspect_nonexistent_project_returns_empty(populated_service):
    """IntrospectRegistrations with unknown project_id returns empty list."""
    mock_unit = _mock_unit(payload={"project_id": "nonexistent"})

    with patch(
        "contextunity.router.service.mixins.introspection.parse_unit",
        return_value=mock_unit,
    ):
        response = await populated_service.IntrospectRegistrations(
            request=MagicMock(), context=MagicMock()
        )

    from google.protobuf.json_format import MessageToDict

    payload = MessageToDict(response.payload)
    assert payload["projects"] == []


@pytest.mark.asyncio
async def test_introspect_contains_tools(populated_service):
    """Response contains tool names and types."""
    mock_unit = _mock_unit()

    with patch(
        "contextunity.router.service.mixins.introspection.parse_unit",
        return_value=mock_unit,
    ):
        response = await populated_service.IntrospectRegistrations(
            request=MagicMock(), context=MagicMock()
        )

    from google.protobuf.json_format import MessageToDict

    project = MessageToDict(response.payload)["projects"][0]
    assert len(project["tools"]) == 1
    assert project["tools"][0]["name"] == "execute_test_sql"
    assert project["tools"][0]["type"] == "sql"


@pytest.mark.asyncio
async def test_introspect_contains_graph_structure(populated_service):
    """Response contains graph with sanitized nodes and edges."""
    mock_unit = _mock_unit()

    with patch(
        "contextunity.router.service.mixins.introspection.parse_unit",
        return_value=mock_unit,
    ):
        response = await populated_service.IntrospectRegistrations(
            request=MagicMock(), context=MagicMock()
        )

    from google.protobuf.json_format import MessageToDict

    project = MessageToDict(response.payload)["projects"][0]
    assert "analytics" in project["graphs"]
    graph = project["graphs"]["analytics"]

    # Nodes
    node_names = [n["name"] for n in graph["nodes"]]
    assert "planner" in node_names
    assert "executor" in node_names
    assert "verifier" in node_names

    # Planner has model and pii
    planner = next(n for n in graph["nodes"] if n["name"] == "planner")
    assert planner["model"] == "openai/gpt-5-mini"
    assert planner["pii_masking"] is True

    # Executor has tool_binding
    executor = next(n for n in graph["nodes"] if n["name"] == "executor")
    assert executor["tool_binding"] == "federated:execute_test_sql"

    # Edges
    assert len(graph["edges"]) == 4
    conditional = next(e for e in graph["edges"] if e.get("condition_key"))
    assert conditional["condition_key"] == "valid"
    assert conditional["condition_map"]["true"] == "__end__"


@pytest.mark.asyncio
async def test_introspect_contains_policy(populated_service):
    """Response contains sanitized policy with model names."""
    mock_unit = _mock_unit()

    with patch(
        "contextunity.router.service.mixins.introspection.parse_unit",
        return_value=mock_unit,
    ):
        response = await populated_service.IntrospectRegistrations(
            request=MagicMock(), context=MagicMock()
        )

    from google.protobuf.json_format import MessageToDict

    project = MessageToDict(response.payload)["projects"][0]
    policy = project["policy"]
    assert policy["default_llm"] == "openai/gpt-5-mini"
    assert "inception/mercury-2" in policy["fallback_llms"]
    assert policy["langfuse_tracing"] is True


@pytest.mark.asyncio
async def test_introspect_marks_default_graph(populated_service):
    """Default graph is marked with default=True."""
    mock_unit = _mock_unit()

    with patch(
        "contextunity.router.service.mixins.introspection.parse_unit",
        return_value=mock_unit,
    ):
        response = await populated_service.IntrospectRegistrations(
            request=MagicMock(), context=MagicMock()
        )

    from google.protobuf.json_format import MessageToDict

    project = MessageToDict(response.payload)["projects"][0]
    analytics = project["graphs"]["analytics"]
    assert analytics.get("default") is True


@pytest.mark.asyncio
async def test_introspect_strips_secrets(populated_service):
    """Response must NOT contain project_secret, api_keys, stream_secret, or model_secret_ref."""
    # Add secret-looking data to configs
    populated_service._project_configs["test_project"]["graph"]["analytics"]["nodes"].append(
        {
            "name": "secret_node",
            "type": "llm",
            "model": "secret/model",
            "model_secret_ref": "env:MY_SECRET",
        }
    )

    mock_unit = _mock_unit()

    with patch(
        "contextunity.router.service.mixins.introspection.parse_unit",
        return_value=mock_unit,
    ):
        response = await populated_service.IntrospectRegistrations(
            request=MagicMock(), context=MagicMock()
        )

    import json

    from google.protobuf.json_format import MessageToDict

    payload = MessageToDict(response.payload)
    payload_str = json.dumps(payload)

    # Secret fields must be stripped
    assert "model_secret_ref" not in payload_str
    assert "project_secret" not in payload_str
    assert "stream_secret" not in payload_str
    assert "api_keys" not in payload_str


@pytest.mark.asyncio
async def test_introspect_empty_service():
    """IntrospectRegistrations on empty service returns empty list."""
    svc = DummyIntrospectionService()
    mock_unit = _mock_unit()

    with patch(
        "contextunity.router.service.mixins.introspection.parse_unit",
        return_value=mock_unit,
    ):
        response = await svc.IntrospectRegistrations(request=MagicMock(), context=MagicMock())

    from google.protobuf.json_format import MessageToDict

    payload = MessageToDict(response.payload)
    assert payload["projects"] == []


@pytest.mark.asyncio
async def test_introspect_contains_services(populated_service):
    """Response contains enabled services."""
    mock_unit = _mock_unit()

    with patch(
        "contextunity.router.service.mixins.introspection.parse_unit",
        return_value=mock_unit,
    ):
        response = await populated_service.IntrospectRegistrations(
            request=MagicMock(), context=MagicMock()
        )

    from google.protobuf.json_format import MessageToDict

    project = MessageToDict(response.payload)["projects"][0]
    services = project["services"]
    assert services["router"]["enabled"] is True
    assert services["brain"]["enabled"] is True
    assert services["zero"]["enabled"] is True
