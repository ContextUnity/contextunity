"""Public bootstrap seam for toolkit-qualified federated tool identities."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path

import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.config import reset_core_config
from contextunity.core.manifest import ContextUnityProject
from contextunity.core.manifest.generators import ArtifactGenerator
from contextunity.core.manifest.router import RouterGraph, RouterNode, ToolkitOverride, ToolkitRef
from contextunity.core.narrowing import as_json_dict, as_json_dict_list, as_str
from contextunity.core.sdk.bootstrap import api as bootstrap_api
from contextunity.core.sdk.bootstrap import helpers as bootstrap_helpers
from contextunity.core.sdk.bootstrap import loop as bootstrap_loop
from contextunity.core.sdk.bootstrap.api import resolve_toolkits
from contextunity.core.sdk.client import close_contextunity_runtimes
from contextunity.core.sdk.clients.router import RouterClient
from contextunity.core.sdk.config import ProjectBootstrapConfig
from contextunity.core.sdk.identity import reset_project_identity
from contextunity.core.sdk.streaming import bidi as streaming_bidi
from contextunity.core.sdk.streaming.bidi import (
    AsyncCancellableStream,
    FederatedToolCallContext,
    StreamLoopControl,
)
from contextunity.core.sdk.toolkit import FederatedToolkit, ToolConfig, ToolDefinition, ToolkitResolutionError, tool
from contextunity.core.sdk.tools import BaseTool, FunctionTool, ToolRegistry, federated_tool
from contextunity.core.sdk.types import GrpcMetadata, ToolHandler, ToolPayload
from contextunity.core.signing import reset_signing_backend
from contextunity.core.types import JsonObject, JsonValue

pytestmark = pytest.mark.unit


class IdentityAlphaToolkit(FederatedToolkit):
    """First side of the shared-name identity contract."""

    @tool()
    def summarize(self) -> str:
        return "alpha"

    @tool()
    def alpha_visible(self) -> str:
        return "alpha-visible"

    @tool()
    def alpha_private(self) -> str:
        return "alpha-private"


class IdentityBetaToolkit(FederatedToolkit):
    """Second side of the shared-name identity contract."""

    @tool()
    def summarize(self) -> str:
        return "beta"

    @tool()
    def beta_visible(self) -> str:
        return "beta-visible"

    @tool()
    def beta_private(self) -> str:
        return "beta-private"


@pytest.fixture(autouse=True)
def clean_tool_registry() -> Iterator[None]:
    ToolRegistry.clear()
    yield
    ToolRegistry.clear()


@pytest.fixture
def isolated_bootstrap_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("CU_PLATFORM_SECRET", "toolkit-identity-test-secret")
    monkeypatch.setenv("CU_ROUTER_URL", "dns:///router")
    monkeypatch.setattr(bootstrap_helpers, "_is_bootstrapped", False)
    reset_core_config()
    reset_signing_backend()
    reset_project_identity()
    ToolRegistry.clear()
    yield
    close_contextunity_runtimes(timeout=2.0)
    ToolRegistry.clear()
    reset_signing_backend()
    reset_project_identity()
    reset_core_config()


def _write_project_manifest(path: Path, project: ContextUnityProject) -> None:
    manifest_data = project.model_dump(mode="json", by_alias=True, exclude_none=True)
    path.write_text(json.dumps(manifest_data), encoding="utf-8")


def _capture_bootstrap_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[list[str], ToolHandler | None, ToolPayload]]:
    calls: list[tuple[list[str], ToolHandler | None, ToolPayload]] = []

    def capture_bootstrap_loop(
        _router_url: str,
        _project_id: str,
        payload: ToolPayload,
        tool_names: list[str],
        tool_handler: ToolHandler | None,
        *_transport_args: object,
    ) -> None:
        calls.append((list(tool_names), tool_handler, payload))

    monkeypatch.setattr(bootstrap_api, "bootstrap_loop", capture_bootstrap_loop)
    return calls


def _run_public_bootstrap(
    project: ContextUnityProject,
    tmp_path: Path,
    *,
    tool_handler: ToolHandler | None = None,
    start_executor: bool = True,
) -> None:
    manifest_path = tmp_path / "contextunity.project.json"
    _write_project_manifest(manifest_path, project)
    bootstrap_api.register_and_start(
        config=ProjectBootstrapConfig(manifest_path=str(manifest_path), router_url="dns:///router"),
        prompt_map={},
        tool_handler=tool_handler,
        background=False,
        start_executor=start_executor,
        graceful_fallback=False,
    )


def _project(
    toolkits: list[JsonObject],
    bindings: list[str],
    *,
    allowed_tools: list[str] | None = None,
) -> ContextUnityProject:
    nodes: list[JsonValue] = []
    for index, binding in enumerate(bindings):
        node: JsonObject = {"name": f"node_{index}", "type": "tool", "tool_binding": binding}
        if index == 0 and allowed_tools is not None:
            allowed_tool_values: list[JsonValue] = []
            allowed_tool_values.extend(allowed_tools)
            node["tools"] = allowed_tool_values
        nodes.append(node)

    last_node = max(len(bindings) - 1, 0)
    edge: JsonObject = {"from_node": "node_0", "to_node": f"node_{last_node}"}
    edges: list[JsonValue] = [edge]
    toolkit_refs: list[JsonValue] = []
    toolkit_refs.extend(toolkits)
    graph: JsonObject = {"nodes": nodes, "edges": edges, "toolkits": toolkit_refs}
    graph_map: JsonObject = {"main": graph}
    router_config: JsonObject = {"models_ref": "router/models.yaml"}
    router: JsonObject = {"default_graph": "main", "graph": graph_map, "config": router_config}
    services: JsonObject = {}
    for service_name in ("router", "brain", "worker", "shield"):
        service: JsonObject = {"enabled": service_name == "router"}
        services[service_name] = service
    project_data: JsonObject = {"id": "toolkit_identity", "name": "ToolkitIdentity"}
    payload: JsonObject = {
        "apiVersion": "contextunity/v1alpha8",
        "kind": "ContextUnityProject",
        "project": project_data,
        "services": services,
        "router": router,
    }
    return ContextUnityProject.model_validate(payload)


def _main_config(project: ContextUnityProject) -> JsonObject:
    bundle = ArtifactGenerator(project).generate_router_registration_bundle()
    bundle_graphs = as_json_dict(bundle.model_dump(exclude_none=True)["graph"])
    return as_json_dict(as_json_dict(bundle_graphs["main"])["config"])


def _main_graph(project: ContextUnityProject) -> RouterGraph:
    assert project.router is not None
    assert project.router.graph is not None
    return project.router.graph["main"]


def test_qualified_toolkit_references_are_valid_in_both_manifest_fields() -> None:
    node = RouterNode.model_validate(
        {
            "name": "agent",
            "tool_binding": "federated:IdentityAlphaToolkit.summarize",
            "tools": ["federated:IdentityBetaToolkit.summarize"],
        }
    )

    assert node.tool_binding == "federated:IdentityAlphaToolkit.summarize"
    assert node.tools == ["federated:IdentityBetaToolkit.summarize"]


def test_qualified_colliding_toolkits_compile_to_distinct_router_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _project(
        toolkits=[
            {
                "name": "IdentityAlphaToolkit",
                "exclude": ["alpha_private"],
                "overrides": {"summarize": {"timeout": 17}},
            },
            {
                "name": "IdentityBetaToolkit",
                "exclude": ["beta_private"],
                "overrides": {"summarize": {"timeout": 29}},
            },
        ],
        bindings=[
            "federated:IdentityAlphaToolkit.summarize",
            "federated:IdentityBetaToolkit.summarize",
        ],
        allowed_tools=[
            "federated:IdentityAlphaToolkit.alpha_visible",
            "federated:IdentityBetaToolkit.beta_visible",
        ],
    )
    registered: dict[str, FunctionTool] = {}
    original_register = ToolRegistry.register

    def capture_registration(_cls: type[ToolRegistry], candidate: BaseTool) -> None:
        original_register(candidate)
        if isinstance(candidate, FunctionTool):
            registered[candidate.name] = candidate

    monkeypatch.setattr(ToolRegistry, "register", classmethod(capture_registration))

    resolve_toolkits(project)

    assert set(ToolRegistry.tool_names()) == {
        "IdentityAlphaToolkit.summarize_main",
        "IdentityAlphaToolkit.alpha_visible",
        "IdentityBetaToolkit.summarize_main",
        "IdentityBetaToolkit.beta_visible",
    }
    for name, timeout in (
        ("IdentityAlphaToolkit.summarize_main", 17),
        ("IdentityBetaToolkit.summarize_main", 29),
    ):
        tool_config: object = getattr(registered[name].fn, "tool_config", None)
        assert isinstance(tool_config, ToolConfig)
        assert tool_config.timeout == timeout

    graph = _main_graph(project)
    assert graph.federated_tool_map == {
        "IdentityAlphaToolkit.summarize": "IdentityAlphaToolkit.summarize_main",
        "IdentityAlphaToolkit.alpha_visible": "IdentityAlphaToolkit.alpha_visible",
        "alpha_visible": "IdentityAlphaToolkit.alpha_visible",
        "IdentityBetaToolkit.summarize": "IdentityBetaToolkit.summarize_main",
        "IdentityBetaToolkit.beta_visible": "IdentityBetaToolkit.beta_visible",
        "beta_visible": "IdentityBetaToolkit.beta_visible",
    }
    assert graph.federated_tool_map.get("summarize") is None
    assert IdentityAlphaToolkit.discover_tools().keys() == {"summarize", "alpha_visible", "alpha_private"}
    assert IdentityBetaToolkit.discover_tools().keys() == {"summarize", "beta_visible", "beta_private"}

    graph_config = _main_config(project)
    federated_tools = as_json_dict_list(graph_config["federated_tools"])
    assert {
        "IdentityAlphaToolkit.summarize_main",
        "IdentityAlphaToolkit.alpha_visible",
        "IdentityBetaToolkit.summarize_main",
        "IdentityBetaToolkit.beta_visible",
    } == {as_str(tool_def["name"]) for tool_def in federated_tools}
    assert "summarize" not in {as_str(tool_def["name"]) for tool_def in federated_tools}
    federated_map = as_json_dict(graph_config["federated_tool_map"])
    assert federated_map == {
        "IdentityAlphaToolkit.summarize": "IdentityAlphaToolkit.summarize_main",
        "IdentityAlphaToolkit.alpha_visible": "IdentityAlphaToolkit.alpha_visible",
        "alpha_visible": "IdentityAlphaToolkit.alpha_visible",
        "IdentityBetaToolkit.summarize": "IdentityBetaToolkit.summarize_main",
        "IdentityBetaToolkit.beta_visible": "IdentityBetaToolkit.beta_visible",
        "beta_visible": "IdentityBetaToolkit.beta_visible",
    }
    handler = ToolRegistry.build_handler()
    assert handler is not None
    for tool_name, expected_result in (
        ("IdentityAlphaToolkit.summarize_main", "alpha"),
        ("IdentityBetaToolkit.summarize_main", "beta"),
    ):
        context = FederatedToolCallContext(
            project_id="toolkit_identity",
            tool_name=tool_name,
            request_id=f"request-{expected_result}",
            caller_tenant="tenant-alpha",
        )
        assert handler(tool_name, {}, context) == {"result": expected_result}


def test_unique_legacy_bare_binding_resolves_to_canonical_toolkit_id() -> None:
    project = _project(toolkits=[{"name": "IdentityAlphaToolkit"}], bindings=["federated:summarize"])

    resolve_toolkits(project)

    graph = _main_graph(project)
    assert graph.nodes is not None
    node = graph.nodes[0]
    assert node.meta is not None
    assert node.meta.handler == "IdentityAlphaToolkit.summarize"
    assert graph.federated_tool_map["summarize"] == "IdentityAlphaToolkit.summarize"
    assert "IdentityAlphaToolkit.summarize" in ToolRegistry.tool_names()


def test_unmatched_qualified_binding_remains_unresolved_in_generated_bundle() -> None:
    project = _project(
        toolkits=[{"name": "IdentityAlphaToolkit"}],
        bindings=["federated:IdentityMissingToolkit.lookup"],
    )

    resolve_toolkits(project)

    graph = _main_graph(project)
    assert "IdentityMissingToolkit.lookup" not in graph.federated_tool_map
    graph_config = _main_config(project)
    node_tool_bindings = as_json_dict(graph_config["node_tool_bindings"])
    assert as_json_dict(node_tool_bindings["node_0"]) == {"IdentityMissingToolkit.lookup": "execute"}
    federated_tools = as_json_dict_list(graph_config["federated_tools"])
    assert "IdentityMissingToolkit.lookup" in {as_str(tool_def["name"]) for tool_def in federated_tools}


@pytest.mark.parametrize(
    ("bindings", "allowed_tools"),
    (
        (["federated:summarize"], None),
        (["federated:alpha_visible"], ["federated:summarize"]),
    ),
    ids=("tool-binding", "agent-tool-allowlist"),
)
def test_ambiguous_legacy_bare_binding_fails_before_registry_mutation(
    bindings: list[str],
    allowed_tools: list[str] | None,
) -> None:
    project = _project(
        toolkits=[{"name": "IdentityAlphaToolkit"}, {"name": "IdentityBetaToolkit"}],
        bindings=bindings,
        allowed_tools=allowed_tools,
    )
    before = ToolRegistry.tool_names()

    with pytest.raises(ToolkitResolutionError, match="(?i)ambiguous"):
        resolve_toolkits(project)

    assert ToolRegistry.tool_names() == before


def test_raw_federated_binding_without_toolkits_keeps_its_bare_name() -> None:
    project = _project(toolkits=[], bindings=["federated:external_lookup"])

    resolve_toolkits(project)
    graph_config = _main_config(project)

    node_tool_bindings = as_json_dict(graph_config["node_tool_bindings"])
    assert as_json_dict(node_tool_bindings["node_0"]) == {"external_lookup": "execute"}
    federated_tools = as_json_dict_list(graph_config["federated_tools"])
    assert [as_str(tool_def["name"]) for tool_def in federated_tools] == ["external_lookup"]
    assert "federated_tool_map" not in graph_config


def test_unique_bare_tool_allowlist_resolves_in_generated_bundle() -> None:
    project = _project(
        toolkits=[{"name": "IdentityAlphaToolkit"}],
        bindings=["federated:alpha_visible"],
        allowed_tools=["federated:summarize"],
    )

    resolve_toolkits(project)
    graph_config = _main_config(project)

    federated_map = as_json_dict(graph_config["federated_tool_map"])
    assert federated_map["summarize"] == "IdentityAlphaToolkit.summarize"
    assert federated_map["alpha_visible"] == "IdentityAlphaToolkit.alpha_visible"


@pytest.mark.parametrize(
    ("prepopulate_registry", "repeat_toolkit_ref"),
    ((False, False), (True, False), (False, True), (True, True)),
    ids=("empty-registry", "existing-registry", "equivalent-refs", "existing-and-equivalent-refs"),
)
def test_public_bootstrap_builds_current_handler_and_exact_physical_inventory(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
    prepopulate_registry: bool,
    repeat_toolkit_ref: bool,
) -> None:
    del isolated_bootstrap_state
    if prepopulate_registry:

        @federated_tool("project.existing")
        def existing_tool() -> str:
            return "existing"

        assert callable(existing_tool)

    toolkit_refs: list[JsonObject] = [{"name": "IdentityAlphaToolkit"}]
    if repeat_toolkit_ref:
        toolkit_refs.append({"name": "IdentityAlphaToolkit"})
    project = _project(toolkits=toolkit_refs, bindings=["federated:summarize"])
    calls = _capture_bootstrap_calls(monkeypatch)

    _run_public_bootstrap(project, tmp_path)

    expected_tool_names = sorted(
        (
            "IdentityAlphaToolkit.alpha_private",
            "IdentityAlphaToolkit.alpha_visible",
            "IdentityAlphaToolkit.summarize",
        )
    )
    assert len(calls) == 1
    stream_names, handler, payload = calls[0]
    assert stream_names == expected_tool_names
    assert handler is not None

    bundle = as_json_dict(payload["bundle"])
    bundle_graphs = as_json_dict(bundle["graph"])
    main_graph = as_json_dict(bundle_graphs["main"])
    graph_config = as_json_dict(main_graph["config"])
    federated_tools = as_json_dict_list(graph_config["federated_tools"])
    assert sorted(as_str(tool_def["name"]) for tool_def in federated_tools) == expected_tool_names
    node_tool_bindings = as_json_dict(graph_config["node_tool_bindings"])
    assert as_json_dict(node_tool_bindings["node_0"]) == {"summarize": "execute"}
    assert as_json_dict(graph_config["federated_tool_map"])["summarize"] == "IdentityAlphaToolkit.summarize"

    context = FederatedToolCallContext(
        project_id="toolkit_identity",
        tool_name="IdentityAlphaToolkit.summarize",
        request_id="identity-request",
        caller_tenant="tenant-alpha",
    )
    assert handler("IdentityAlphaToolkit.summarize", {}, context) == {"result": "alpha"}
    if prepopulate_registry:
        assert handler("project.existing", {}, context) == {"result": "existing"}
    expected_registry_names: list[str] = list(expected_tool_names)
    if prepopulate_registry:
        expected_registry_names.append("project.existing")
    assert sorted(ToolRegistry.tool_names()) == sorted(expected_registry_names)


def test_public_bootstrap_keeps_same_attribute_inherited_tool_single(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
) -> None:
    del isolated_bootstrap_state

    class InheritedBaseToolkit(FederatedToolkit):
        @tool()
        def summarize(self) -> str:
            return "base"

    class InheritedOverrideToolkit(InheritedBaseToolkit):
        @tool()
        def summarize(self) -> str:
            return "derived"

    canonical_name = f"{InheritedOverrideToolkit.__name__}.summarize"
    calls = _capture_bootstrap_calls(monkeypatch)
    project = _project(
        toolkits=[{"name": InheritedOverrideToolkit.__name__}],
        bindings=[f"federated:{canonical_name}"],
    )

    _run_public_bootstrap(project, tmp_path)

    assert len(calls) == 1
    stream_names, handler, payload = calls[0]
    assert stream_names == [canonical_name]
    assert handler is not None
    assert ToolRegistry.tool_names() == [canonical_name]
    bundle = as_json_dict(payload["bundle"])
    graph_config = as_json_dict(as_json_dict(as_json_dict(bundle["graph"])["main"])["config"])
    physical_inventory = [as_str(item["name"]) for item in as_json_dict_list(graph_config["federated_tools"])]
    assert physical_inventory == [canonical_name]


def test_public_bootstrap_deduplicates_repeated_stateful_toolkit_instances(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
) -> None:
    del isolated_bootstrap_state

    class StatefulRepeatedToolkit(FederatedToolkit, stateful=True):
        @tool()
        def summarize(self) -> str:
            return "stateful"

    canonical_name = f"{StatefulRepeatedToolkit.__name__}.summarize"
    calls = _capture_bootstrap_calls(monkeypatch)
    project = _project(
        toolkits=[{"name": StatefulRepeatedToolkit.__name__}, {"name": StatefulRepeatedToolkit.__name__}],
        bindings=[f"federated:{canonical_name}"],
    )

    _run_public_bootstrap(project, tmp_path)

    assert len(calls) == 1
    stream_names, handler, payload = calls[0]
    assert stream_names == [canonical_name]
    assert handler is not None
    assert ToolRegistry.tool_names() == [canonical_name]
    bundle = as_json_dict(payload["bundle"])
    graph_config = as_json_dict(as_json_dict(as_json_dict(bundle["graph"])["main"])["config"])
    physical_inventory = [as_str(item["name"]) for item in as_json_dict_list(graph_config["federated_tools"])]
    assert physical_inventory == [canonical_name]
    context = FederatedToolCallContext(
        project_id="toolkit_identity",
        tool_name=canonical_name,
        request_id="stateful-repeat",
        caller_tenant="tenant-alpha",
    )
    assert handler(canonical_name, {}, context) == {"result": "stateful"}


def test_public_bootstrap_rejects_foreign_canonical_collision_before_publication(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
) -> None:
    del isolated_bootstrap_state

    @federated_tool("IdentityAlphaToolkit.summarize")
    def foreign_tool(*, ctx: FederatedToolCallContext) -> str:
        del ctx
        return "foreign"

    assert callable(foreign_tool)
    canonical_name = "IdentityAlphaToolkit.summarize"
    registry_before = ToolRegistry.tool_names()
    calls = _capture_bootstrap_calls(monkeypatch)
    project = _project(
        toolkits=[{"name": "IdentityAlphaToolkit"}],
        bindings=[f"federated:{canonical_name}"],
    )

    with pytest.raises(ToolkitResolutionError, match="IdentityAlphaToolkit.summarize"):
        _run_public_bootstrap(project, tmp_path)

    assert calls == []
    assert ToolRegistry.tool_names() == registry_before
    context = FederatedToolCallContext(
        project_id="toolkit_identity",
        tool_name=canonical_name,
        request_id="identity-request",
        caller_tenant="tenant-alpha",
    )
    foreign_handler = ToolRegistry.build_handler()
    assert foreign_handler is not None
    assert foreign_handler(canonical_name, {}, context) == {"result": "foreign"}


def test_public_bootstrap_rejects_duplicate_decorated_tool_names_before_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
) -> None:
    del isolated_bootstrap_state

    class DuplicateToolNameToolkit(FederatedToolkit):
        @tool("same")
        def first(self) -> str:
            return "first"

        @tool("same")
        def second(self) -> str:
            return "second"

    @federated_tool("project.existing")
    def existing_tool() -> str:
        return "existing"

    assert callable(existing_tool)
    registry_before = ToolRegistry.tool_names()
    existing_handler = ToolRegistry.build_handler()
    assert existing_handler is not None
    context = FederatedToolCallContext(
        project_id="toolkit_identity",
        tool_name="project.existing",
        request_id="existing-before",
        caller_tenant="tenant-alpha",
    )
    assert existing_handler("project.existing", {}, context) == {"result": "existing"}

    calls = _capture_bootstrap_calls(monkeypatch)
    project = _project(
        toolkits=[{"name": DuplicateToolNameToolkit.__name__}],
        bindings=[f"federated:{DuplicateToolNameToolkit.__name__}.same"],
        allowed_tools=["federated:project.existing"],
    )
    graph = _main_graph(project)
    assert graph.nodes is not None
    node = graph.nodes[0]
    assert node.meta is None
    assert node.tools == ["federated:project.existing"]
    assert graph.federated_tool_map == {}

    with pytest.raises(ToolkitResolutionError, match="(?i)duplicate.*same|same.*duplicate"):
        _run_public_bootstrap(project, tmp_path)

    assert calls == []
    assert ToolRegistry.tool_names() == registry_before
    assert graph.federated_tool_map == {}
    assert node.meta is None
    assert node.tools == ["federated:project.existing"]
    assert existing_handler("project.existing", {}, context) == {"result": "existing"}


def test_public_bootstrap_rejects_distinct_discovered_callables_for_one_physical_name(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
) -> None:
    del isolated_bootstrap_state

    @tool("same")
    async def first_implementation(*args: object, **kwargs: object) -> object:
        del args, kwargs
        return "first"

    @tool("same")
    async def second_implementation(*args: object, **kwargs: object) -> object:
        del args, kwargs
        return "second"

    discovery_count = 0

    class ChangingDiscoveryToolkit(FederatedToolkit):
        @classmethod
        def discover_tools(cls, *args: object, **kwargs: object) -> dict[str, ToolDefinition]:
            nonlocal discovery_count
            del cls, args, kwargs
            implementation = first_implementation if discovery_count == 0 else second_implementation
            discovery_count += 1
            return {
                "same": ToolDefinition(
                    name="same",
                    fn=implementation,
                    config=ToolConfig(),
                    implementation=implementation,
                )
            }

    @federated_tool("project.existing")
    def existing_tool() -> str:
        return "existing"

    assert callable(existing_tool)
    registry_before = ToolRegistry.tool_names()
    existing_handler = ToolRegistry.build_handler()
    assert existing_handler is not None
    context = FederatedToolCallContext(
        project_id="toolkit_identity",
        tool_name="project.existing",
        request_id="existing-before",
        caller_tenant="tenant-alpha",
    )
    assert existing_handler("project.existing", {}, context) == {"result": "existing"}

    calls = _capture_bootstrap_calls(monkeypatch)
    toolkit_name = ChangingDiscoveryToolkit.__name__
    project = _project(
        toolkits=[{"name": toolkit_name}, {"name": toolkit_name}],
        bindings=[f"federated:{toolkit_name}.same"],
        allowed_tools=["federated:project.existing"],
    )
    graph = _main_graph(project)
    assert graph.nodes is not None
    node = graph.nodes[0]
    assert node.meta is None
    assert node.tools == ["federated:project.existing"]
    assert graph.federated_tool_map == {}

    with pytest.raises(ToolkitResolutionError, match="(?i)conflicting.*physical"):
        _run_public_bootstrap(project, tmp_path)

    assert discovery_count == 2
    assert calls == []
    assert ToolRegistry.tool_names() == registry_before
    assert graph.federated_tool_map == {}
    assert node.meta is None
    assert node.tools == ["federated:project.existing"]
    assert existing_handler("project.existing", {}, context) == {"result": "existing"}


@pytest.mark.parametrize(
    "override_first",
    (False, True),
    ids=("default-before-override", "override-before-default"),
)
def test_public_bootstrap_rejects_conflicting_repeated_identity_before_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
    override_first: bool,
) -> None:
    del isolated_bootstrap_state

    @federated_tool("project.existing")
    def existing_tool() -> str:
        return "existing"

    assert callable(existing_tool)
    registry_before = ToolRegistry.tool_names()
    existing_handler = ToolRegistry.build_handler()
    assert existing_handler is not None
    context = FederatedToolCallContext(
        project_id="toolkit_identity",
        tool_name="project.existing",
        request_id="existing-before",
        caller_tenant="tenant-alpha",
    )
    assert existing_handler("project.existing", {}, context) == {"result": "existing"}
    calls = _capture_bootstrap_calls(monkeypatch)
    toolkit_refs: list[JsonObject] = [
        {"name": "IdentityAlphaToolkit"},
        {"name": "IdentityAlphaToolkit", "overrides": {"summarize": {"timeout": 17}}},
    ]
    if override_first:
        toolkit_refs.reverse()
    project = _project(
        toolkits=toolkit_refs,
        bindings=["federated:IdentityAlphaToolkit.summarize"],
    )
    graph = _main_graph(project)
    assert graph.nodes is not None
    node = graph.nodes[0]
    node.tools = ["federated:IdentityAlphaToolkit.alpha_visible"]
    assert graph.federated_tool_map == {}
    assert node.meta is None
    assert node.tools == ["federated:IdentityAlphaToolkit.alpha_visible"]

    with pytest.raises(ToolkitResolutionError, match="(?i)conflict"):
        resolve_toolkits(project)

    assert graph.federated_tool_map == {}
    assert node.meta is None
    assert node.tools == ["federated:IdentityAlphaToolkit.alpha_visible"]
    assert ToolRegistry.tool_names() == registry_before
    assert existing_handler("project.existing", {}, context) == {"result": "existing"}

    with pytest.raises(ToolkitResolutionError, match="(?i)conflict"):
        _run_public_bootstrap(project, tmp_path)

    assert calls == []
    assert ToolRegistry.tool_names() == registry_before
    assert graph.federated_tool_map == {}
    assert node.meta is None
    assert node.tools == ["federated:IdentityAlphaToolkit.alpha_visible"]
    assert existing_handler("project.existing", {}, context) == {"result": "existing"}


def test_public_bootstrap_exports_node_local_toolkits_without_router_metadata_leak(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
) -> None:
    del isolated_bootstrap_state
    project = _project(
        toolkits=[],
        bindings=["federated:IdentityAlphaToolkit.summarize"],
    )
    graph = _main_graph(project)
    assert graph.nodes is not None
    graph.nodes[0].toolkits = [
        ToolkitRef(
            name="IdentityAlphaToolkit",
            overrides={"summarize": ToolkitOverride(timeout=19, retries=None, retry_policy=None)},
        )
    ]
    calls = _capture_bootstrap_calls(monkeypatch)

    _run_public_bootstrap(project, tmp_path)

    assert len(calls) == 1
    stream_names, handler, payload = calls[0]
    expected_names = sorted(
        (
            "IdentityAlphaToolkit.alpha_private",
            "IdentityAlphaToolkit.alpha_visible",
            "IdentityAlphaToolkit.summarize_main",
        )
    )
    assert stream_names == expected_names
    assert handler is not None
    bundle = as_json_dict(payload["bundle"])
    graph_entries = as_json_dict(bundle["graph"])
    graph_entry = as_json_dict(graph_entries["main"])
    serialized_nodes = as_json_dict_list(graph_entry["nodes"])
    assert all("toolkits" not in node for node in serialized_nodes)
    graph_config = as_json_dict(graph_entry["config"])
    federated_tools = as_json_dict_list(graph_config["federated_tools"])
    assert sorted(as_str(tool_def["name"]) for tool_def in federated_tools) == expected_names
    node_bindings = as_json_dict(graph_config["node_tool_bindings"])
    assert as_json_dict(node_bindings["node_0"]) == {"IdentityAlphaToolkit.summarize": "execute"}
    federated_map = as_json_dict(graph_config["federated_tool_map"])
    assert federated_map["IdentityAlphaToolkit.summarize"] == "IdentityAlphaToolkit.summarize_main"
    assert federated_map["summarize"] == "IdentityAlphaToolkit.summarize_main"
    context = FederatedToolCallContext(
        project_id="toolkit_identity",
        tool_name="IdentityAlphaToolkit.summarize_main",
        request_id="node-local-override",
        caller_tenant="tenant-alpha",
    )
    assert handler("IdentityAlphaToolkit.summarize_main", {}, context) == {"result": "alpha"}


def test_public_bootstrap_expands_node_local_toolkits_to_agent_allowlist(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
) -> None:
    del isolated_bootstrap_state
    project = _project(toolkits=[], bindings=["federated:IdentityAlphaToolkit.summarize"])
    graph = _main_graph(project)
    assert graph.nodes is not None
    node = graph.nodes[0]
    node.type = "agent"
    node.tool_binding = None
    node.tools = []
    node.toolkits = [
        ToolkitRef(
            name="IdentityAlphaToolkit",
            exclude=["alpha_private"],
            overrides={"summarize": ToolkitOverride(timeout=19, retries=None, retry_policy=None)},
        )
    ]
    assert node.tools == []
    assert project.router is not None
    assert project.router.graph is not None
    project.router.default_graph = "main-v2"
    project.router.graph["main-v2"] = project.router.graph.pop("main")
    calls = _capture_bootstrap_calls(monkeypatch)

    _run_public_bootstrap(project, tmp_path)

    assert len(calls) == 1
    stream_names, handler, payload = calls[0]
    expected_names = sorted(("IdentityAlphaToolkit.alpha_visible", "IdentityAlphaToolkit.summarize_main-v2"))
    assert stream_names == expected_names
    assert handler is not None
    bundle = as_json_dict(payload["bundle"])
    graph_entries = as_json_dict(bundle["graph"])
    graph_entry = as_json_dict(graph_entries["main-v2"])
    serialized_nodes = as_json_dict_list(graph_entry["nodes"])
    assert len(serialized_nodes) == 1
    assert "toolkits" not in serialized_nodes[0]
    assert serialized_nodes[0]["tools"] == [
        "federated:IdentityAlphaToolkit.alpha_visible",
        "federated:IdentityAlphaToolkit.summarize",
    ]
    graph_config = as_json_dict(graph_entry["config"])
    federated_tools = as_json_dict_list(graph_config["federated_tools"])
    assert sorted(as_str(tool_def["name"]) for tool_def in federated_tools) == expected_names
    federated_map = as_json_dict(graph_config["federated_tool_map"])
    assert federated_map["IdentityAlphaToolkit.summarize"] == "IdentityAlphaToolkit.summarize_main-v2"
    context = FederatedToolCallContext(
        project_id="toolkit_identity",
        tool_name="IdentityAlphaToolkit.summarize_main-v2",
        request_id="agent-node-local-override",
        caller_tenant="tenant-alpha",
    )
    assert handler("IdentityAlphaToolkit.summarize_main-v2", {}, context) == {"result": "alpha"}


def test_agent_toolkit_expansion_preserves_and_deduplicates_existing_logical_refs() -> None:
    project = _project(toolkits=[], bindings=["federated:IdentityAlphaToolkit.summarize"])
    graph = _main_graph(project)
    assert graph.nodes is not None
    node = graph.nodes[0]
    node.type = "agent"
    node.tool_binding = None
    node.tools = ["federated:IdentityAlphaToolkit.summarize"]
    node.toolkits = [
        ToolkitRef(
            name="IdentityAlphaToolkit",
            exclude=["alpha_private"],
            overrides={"summarize": ToolkitOverride(timeout=19, retries=None, retry_policy=None)},
        )
    ]

    resolve_toolkits(project)

    assert node.tools == [
        "federated:IdentityAlphaToolkit.summarize",
        "federated:IdentityAlphaToolkit.alpha_visible",
    ]
    assert graph.federated_tool_map["IdentityAlphaToolkit.summarize"] == "IdentityAlphaToolkit.summarize_main"
    assert sorted(ToolRegistry.tool_names()) == [
        "IdentityAlphaToolkit.alpha_visible",
        "IdentityAlphaToolkit.summarize_main",
    ]


def test_conflicting_node_local_override_leaves_agent_allowlist_unpublished() -> None:
    project = _project(toolkits=[{"name": "IdentityAlphaToolkit"}], bindings=["federated:summarize"])
    graph = _main_graph(project)
    assert graph.nodes is not None
    node = graph.nodes[0]
    node.type = "agent"
    node.tool_binding = None
    node.tools = []
    node.toolkits = [
        ToolkitRef(
            name="IdentityAlphaToolkit",
            overrides={"summarize": ToolkitOverride(timeout=19, retries=None, retry_policy=None)},
        )
    ]

    with pytest.raises(ToolkitResolutionError, match="(?i)conflict"):
        resolve_toolkits(project)

    assert node.tools == []
    assert node.meta is None
    assert graph.federated_tool_map == {}
    assert ToolRegistry.tool_names() == []


@pytest.mark.parametrize("start_executor", (True, False), ids=("executor-on", "executor-off"))
def test_public_bootstrap_preserves_explicit_handler(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
    start_executor: bool,
) -> None:
    del isolated_bootstrap_state
    calls_seen: list[str] = []

    def custom_handler(
        tool_name: str,
        args: ToolPayload,
        auth_ctx: FederatedToolCallContext,
    ) -> ToolPayload:
        del args, auth_ctx
        calls_seen.append(tool_name)
        return {"handled_by": "custom"}

    calls = _capture_bootstrap_calls(monkeypatch)
    project = _project(toolkits=[{"name": "IdentityAlphaToolkit"}], bindings=["federated:summarize"])

    _run_public_bootstrap(project, tmp_path, tool_handler=custom_handler, start_executor=start_executor)

    assert len(calls) == 1
    stream_names, handler, _payload = calls[0]
    assert handler is not None
    assert handler is custom_handler
    if start_executor:
        assert stream_names == sorted(
            (
                "IdentityAlphaToolkit.alpha_private",
                "IdentityAlphaToolkit.alpha_visible",
                "IdentityAlphaToolkit.summarize",
            )
        )
        context = FederatedToolCallContext(
            project_id="toolkit_identity",
            tool_name="IdentityAlphaToolkit.summarize",
            request_id="identity-request",
            caller_tenant="tenant-alpha",
        )
        assert handler("IdentityAlphaToolkit.summarize", {}, context) == {"handled_by": "custom"}
        assert calls_seen == ["IdentityAlphaToolkit.summarize"]
    else:
        assert stream_names == []
        assert calls_seen == []


def test_public_bootstrap_does_not_build_default_handler_when_executor_is_disabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
) -> None:
    del isolated_bootstrap_state
    calls = _capture_bootstrap_calls(monkeypatch)
    project = _project(toolkits=[{"name": "IdentityAlphaToolkit"}], bindings=["federated:summarize"])

    _run_public_bootstrap(project, tmp_path, start_executor=False)

    assert len(calls) == 1
    stream_names, handler, _payload = calls[0]
    assert stream_names == []
    assert handler is None
    assert "IdentityAlphaToolkit.summarize" in ToolRegistry.tool_names()


def test_public_django_bootstrap_dispatches_through_current_runtime_handler(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
) -> None:
    del isolated_bootstrap_state
    manifest_path = tmp_path / "contextunity.project.json"
    _write_project_manifest(
        manifest_path,
        _project(toolkits=[{"name": "IdentityAlphaToolkit"}], bindings=["federated:summarize"]),
    )

    registered = threading.Event()
    stream_completed = threading.Event()
    registered_payloads: list[ToolPayload] = []
    stream_calls: list[tuple[list[str], ToolHandler]] = []
    dispatch_results: list[ToolPayload] = []

    async def register_manifest(
        _client: RouterClient,
        _project_id: str,
        payload: ToolPayload,
        *,
        metadata: GrpcMetadata | None = None,
    ) -> str:
        _ = metadata
        registered_payloads.append(payload)
        registered.set()
        return ""

    async def capture_runtime_stream(
        stream_factory: Callable[[AsyncIterator[contextunit_pb2.ContextUnit]], AsyncCancellableStream],
        project_id: str,
        tool_names: list[str],
        tool_handler: ToolHandler,
        register_fn: Callable[[], Awaitable[object]] | None = None,
        *,
        allowed_tenants: tuple[str, ...] = (),
        resume_window_seconds: int = 300,
        max_cache_entries: int = 1024,
        max_message_bytes: int = 256 * 1024,
        control: StreamLoopControl | None = None,
        on_reconnect: Callable[[], Awaitable[object]] | None = None,
    ) -> None:
        _ = (
            stream_factory,
            register_fn,
            allowed_tenants,
            resume_window_seconds,
            max_cache_entries,
            max_message_bytes,
            control,
            on_reconnect,
        )
        stream_calls.append((list(tool_names), tool_handler))
        call_context = FederatedToolCallContext(
            project_id=project_id,
            tool_name="IdentityAlphaToolkit.summarize",
            request_id="toolkit-identity-request",
            caller_tenant="tenant-alpha",
        )
        dispatch_results.append(
            await asyncio.to_thread(tool_handler, "IdentityAlphaToolkit.summarize", {}, call_context)
        )
        stream_completed.set()

    monkeypatch.setattr(RouterClient, "register_manifest", register_manifest)
    monkeypatch.setattr(streaming_bidi, "run_async_stream_loop", capture_runtime_stream)

    bootstrap_helpers.bootstrap_django(manifest_path=str(manifest_path), background=True)
    assert registered.wait(timeout=5.0)
    assert stream_completed.wait(timeout=5.0)
    assert close_contextunity_runtimes(timeout=2.0)

    assert len(registered_payloads) == 1
    assert len(stream_calls) == 1
    stream_names, handler = stream_calls[0]
    assert stream_names == [
        "IdentityAlphaToolkit.alpha_private",
        "IdentityAlphaToolkit.alpha_visible",
        "IdentityAlphaToolkit.summarize",
    ]
    assert handler is not None
    assert dispatch_results == [{"result": "alpha"}]

    bundle = as_json_dict(registered_payloads[0]["bundle"])
    graph_config = as_json_dict(as_json_dict(as_json_dict(bundle["graph"])["main"])["config"])
    physical_inventory = sorted(as_str(item["name"]) for item in as_json_dict_list(graph_config["federated_tools"]))
    assert physical_inventory == stream_names
    assert as_json_dict(graph_config["federated_tool_map"])["summarize"] == "IdentityAlphaToolkit.summarize"


def test_public_standalone_bootstrap_dispatches_canonical_identity(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    isolated_bootstrap_state: None,
) -> None:
    del isolated_bootstrap_state
    manifest_path = tmp_path / "contextunity.project.json"
    _write_project_manifest(
        manifest_path,
        _project(toolkits=[{"name": "IdentityAlphaToolkit"}], bindings=["federated:summarize"]),
    )

    stream_completed = threading.Event()
    registration_calls: list[tuple[str, str, ToolPayload]] = []
    stream_calls: list[tuple[list[str], ToolHandler]] = []
    dispatch_results: list[ToolPayload] = []

    def register_manifest(
        router_url: str,
        project_id: str,
        payload: ToolPayload,
        _backend: object,
    ) -> str:
        registration_calls.append((router_url, project_id, payload))
        return ""

    def capture_stream(
        *,
        router_url: str,
        project_id: str,
        tool_names: list[str],
        tool_handler: ToolHandler,
        register_fn: Callable[[], object],
        backend: object,
        allowed_tenants: tuple[str, ...],
        resume_window_seconds: int,
        max_cache_entries: int,
        max_message_bytes: int,
    ) -> None:
        _ = (
            router_url,
            register_fn,
            backend,
            allowed_tenants,
            resume_window_seconds,
            max_cache_entries,
            max_message_bytes,
        )
        stream_calls.append((list(tool_names), tool_handler))
        call_context = FederatedToolCallContext(
            project_id=project_id,
            tool_name="IdentityAlphaToolkit.summarize",
            request_id="standalone-toolkit-identity-request",
            caller_tenant="tenant-alpha",
        )
        dispatch_results.append(tool_handler("IdentityAlphaToolkit.summarize", {}, call_context))
        stream_completed.set()

    monkeypatch.setattr(bootstrap_loop, "do_register", register_manifest)
    monkeypatch.setattr(streaming_bidi, "run_stream_loop", capture_stream)

    bootstrap_helpers.bootstrap_standalone(manifest_path=str(manifest_path), background=True)
    assert stream_completed.wait(timeout=5.0)

    assert len(registration_calls) == 1
    assert len(stream_calls) == 1
    stream_names, handler = stream_calls[0]
    assert handler is not None
    assert stream_names == [
        "IdentityAlphaToolkit.alpha_private",
        "IdentityAlphaToolkit.alpha_visible",
        "IdentityAlphaToolkit.summarize",
    ]
    assert dispatch_results == [{"result": "alpha"}]
    bundle = as_json_dict(registration_calls[0][2]["bundle"])
    graph_config = as_json_dict(as_json_dict(as_json_dict(bundle["graph"])["main"])["config"])
    physical_inventory = sorted(as_str(item["name"]) for item in as_json_dict_list(graph_config["federated_tools"]))
    assert physical_inventory == stream_names
    assert as_json_dict(graph_config["federated_tool_map"])["summarize"] == "IdentityAlphaToolkit.summarize"
