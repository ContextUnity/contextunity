"""Defensive component contracts not observable through the public Router RPC."""
# ruff: noqa: I001

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import ContextToken
from contextunity.router.cortex.types import RegisteredProjectConfig

from contextunity.router.service.mixins.execution.graph_runtime import (
    extract_last_user_msg,
    extract_state_update_from_chain_output,
)
from contextunity.router.service.mixins.execution.identity import (
    build_execution_token,
    get_registered_project_config,
    project_id_from_agent_id,
    resolve_dispatcher_tenant_id,
    resolve_execution_project_id,
)
from contextunity.router.service.mixins.execution.trace_projection import extract_answer


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        ({}, ""),
        ({"messages": [SimpleNamespace(content="x" * 5001)]}, "x" * 5000),
        ({"messages": [SimpleNamespace(content=7)]}, "7"),
    ],
)
def test_component_result_coercion_handles_empty_truncated_and_heterogeneous(
    result: dict[str, object], expected: str
) -> None:
    """Bound response text before protobuf serialization can expose it publicly."""
    assert extract_answer(result) == expected


def test_component_identity_rejects_missing_credentials_and_malformed_selector() -> None:
    """Fail closed before a bare selector can select another project's graph."""
    with pytest.raises(SecurityError, match="no allowed_tenants"):
        resolve_dispatcher_tenant_id(None, ContextToken(token_id="missing", allowed_tenants=()))
    with pytest.raises(SecurityError, match="project-qualified"):
        resolve_execution_project_id(graph_selector="bare", resolved_graph_name="bare")


def test_component_identity_keeps_tenant_and_project_separate() -> None:
    """Tenant authorization cannot alias a project-qualified registry name."""
    token = ContextToken(token_id="t", allowed_tenants=("tenant-a",))
    assert resolve_dispatcher_tenant_id("tenant-a", token) == "tenant-a"
    assert (
        resolve_execution_project_id(
            graph_selector="project:project-a:graph", resolved_graph_name="project:project-a:graph"
        )
        == "project-a"
    )


@pytest.mark.parametrize(
    ("agent_id", "expected"),
    [(None, None), ("project-a", "project-a"), ("project:project-a:graph", "project-a")],
)
def test_component_project_selector_coercion(agent_id: str | None, expected: str | None) -> None:
    assert project_id_from_agent_id(agent_id) == expected


def test_component_registration_lookup_requires_exact_project_key() -> None:
    configs: dict[str, RegisteredProjectConfig] = {"project-a": {"project_id": "project-a"}}
    assert get_registered_project_config(configs, "tenant-a", project_id="project-a") == {
        "project_id": "project-a"
    }
    assert get_registered_project_config(configs, "tenant-a", project_id="missing") == {}


def test_component_execution_token_preserves_scope_and_adds_provenance() -> None:
    token = ContextToken(token_id="t", allowed_tenants=("tenant-a",))
    execution_token = build_execution_token(token, agent_id="graph", platform="router")
    assert execution_token.allowed_tenants == ("tenant-a",)
    assert execution_token.provenance == ("router", ">agent:graph")


@pytest.mark.parametrize(
    ("input_data", "expected"),
    [
        ({"messages": [{"role": "user", "content": "latest"}]}, "latest"),
        ({"input": "fallback"}, "fallback"),
    ],
)
def test_component_user_input_extraction(input_data: dict[str, object], expected: str) -> None:
    assert extract_last_user_msg(input_data) == expected


def test_component_chain_output_normalizes_state_update() -> None:
    assert extract_state_update_from_chain_output({"node": {"messages": []}}) == {"messages": []}


pytestmark = pytest.mark.ordinary
