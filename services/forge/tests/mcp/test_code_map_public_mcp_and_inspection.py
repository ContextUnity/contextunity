from __future__ import annotations

from pathlib import Path
from typing import Literal, Protocol, Sequence, runtime_checkable

import pytest
from contextunity.core.types import JsonObject, JsonValue, is_json_dict, is_json_value
from support.code_map_logical_relations import write_test_file

from contextunity.forge.workspace import (
    code_map_service,
)
from contextunity.forge.workspace.code_map import (
    index_builder,
)
from contextunity.forge.workspace.contracts import (
    CodeMapDoctorUncheckedResult,
    CodeMapStaleResult,
)
from contextunity.forge.workspace.identity import LocalWorkspace


def json_object(value: object) -> JsonObject:
    assert is_json_dict(value)
    return value


def json_array(value: object) -> list[JsonValue]:
    assert is_json_value(value)
    assert isinstance(value, list)
    return value


@runtime_checkable
class PublicMcpTool(Protocol):
    def model_dump(
        self,
        *,
        mode: Literal["json"],
        by_alias: bool,
    ) -> object: ...


def tool_schema_catalog(tools: Sequence[object]) -> dict[str, JsonObject]:
    catalog: dict[str, JsonObject] = {}
    for tool in tools:
        assert isinstance(tool, PublicMcpTool)
        serialized_tool = json_object(tool.model_dump(mode="json", by_alias=True))
        name = serialized_tool["name"]
        assert isinstance(name, str)
        catalog[name] = json_object(serialized_tool["inputSchema"])
    return catalog


def assert_schema_constraints(schema: JsonObject, expected: JsonObject) -> None:
    """Assert generated constraints, including nullable union branches."""
    alternatives = [schema, *(json_object(item) for item in json_array(schema.get("anyOf", [])))]
    for key, expected_value in expected.items():
        assert any(candidate.get(key) == expected_value for candidate in alternatives), key


def validate_doctor_response(
    value: object,
) -> CodeMapDoctorUncheckedResult | CodeMapStaleResult:
    """Validate Doctor's status-discriminated public response envelope."""
    response = json_object(value)
    status = response["status"]
    assert isinstance(status, str)
    if status == "ready":
        return CodeMapDoctorUncheckedResult.model_validate(response)
    assert status == "stale"
    return CodeMapStaleResult.model_validate(response)


@pytest.mark.asyncio
async def test_registered_fastmcp_code_map_schemas_publish_bounds_defaults_and_enums() -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    mcp = FastMCP("code-map-schema")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        schemas = tool_schema_catalog(await client.list_tools())

    schema_matrix: dict[str, dict[str, JsonObject]] = {
        "code_map_build": {"force": {"default": False}},
        "code_map_query": {
            "operation": {
                "enum": [
                    "analyze",
                    "diff-impact",
                    "doctor",
                    "discover",
                    "explain",
                    "impact",
                    "inspect",
                    "neighbors",
                    "overview",
                    "path",
                    "query",
                    "slice",
                    "unwired",
                ]
            },
            "selector": {"maxLength": 512},
            "selector_to": {"maxLength": 512},
            "depth": {"minimum": 1, "maximum": 8},
            "limit": {"default": 80, "minimum": 1, "maximum": 100},
            "direction": {"enum": ["both", "in", "out"]},
            "view": {"enum": ["full", "paths-only", "summary"]},
            "profile": {"enum": ["runtime", "contract", "security", "config", "tests", "release"]},
            "with_rationale": {"default": None},
            "query_text": {"minLength": 1, "maxLength": 512},
            "match_mode": {"default": "all", "enum": ["all", "any"]},
            "component": {"minLength": 1, "maxLength": 256},
            "path_prefix": {"minLength": 1, "maxLength": 512},
            "source_class": {"enum": ["any", "production", "test"]},
            "cursor": {"minLength": 1, "maxLength": 2048},
            "analysis_sql": {"minLength": 1, "maxLength": 4096},
            "mode": {"default": None, "enum": ["summary", "candidates", "audit"]},
            "refresh": {"default": "auto", "enum": ["auto", "force", "never"]},
        },
        "code_map_explain": {
            "selector": {"maxLength": 512},
            "depth": {"default": 3, "minimum": 1, "maximum": 8},
            "limit": {"default": 80, "minimum": 1, "maximum": 100},
            "profile": {
                "default": "runtime",
                "enum": ["runtime", "contract", "security", "config", "tests", "release"],
            },
            "refresh": {"default": "auto", "enum": ["auto", "force", "never"]},
        },
        "code_map_inspect": {
            "selector": {"maxLength": 512},
            "context_lines": {"default": 2, "minimum": 1, "maximum": 32},
            "limit": {"default": 40, "minimum": 1, "maximum": 100},
            "refresh": {"default": "auto", "enum": ["auto", "force", "never"]},
        },
        "code_map_impact": {
            "selector": {"maxLength": 512},
            "depth": {"default": 3, "minimum": 1, "maximum": 8},
            "limit": {"default": 80, "minimum": 1, "maximum": 100},
            "view": {"default": "summary", "enum": ["full", "paths-only", "summary"]},
            "profile": {
                "default": "runtime",
                "enum": ["runtime", "contract", "security", "config", "tests", "release"],
            },
            "refresh": {"default": "auto", "enum": ["auto", "force", "never"]},
        },
        "code_map_overview": {
            "component": {"maxLength": 256},
            "path_prefix": {"maxLength": 512},
            "source_class": {"default": "production", "enum": ["any", "production", "test"]},
            "profile": {
                "default": "release",
                "enum": ["runtime", "contract", "security", "config", "tests", "release"],
            },
            "limit": {"default": 40, "minimum": 1, "maximum": 100},
            "refresh": {"default": "auto", "enum": ["auto", "force", "never"]},
        },
        "code_map_analyze": {
            "analysis_sql": {"minLength": 1, "maxLength": 4096},
            "limit": {"default": 50, "minimum": 1, "maximum": 100},
            "refresh": {"default": "auto", "enum": ["auto", "force", "never"]},
        },
        "code_map_prove_removal": {
            "baseline_revision": {"pattern": "^[0-9a-f]{40}$"},
            "corpus_paths": {"minItems": 1, "maxItems": 32},
            "forbidden": {"minItems": 1, "maxItems": 64},
        },
    }
    assert set(schema_matrix) <= set(schemas)
    for tool_name, expected_properties in schema_matrix.items():
        properties = json_object(schemas[tool_name]["properties"])
        assert set(properties) == set(expected_properties)
        for property_name, expected in expected_properties.items():
            assert_schema_constraints(json_object(properties[property_name]), expected)

    forbidden_items = json_object(
        json_object(schemas["code_map_prove_removal"]["properties"])["forbidden"]
    )["items"]
    kinds: set[str] = set()
    for branch in json_array(json_object(forbidden_items)["oneOf"]):
        kind = json_object(json_object(json_object(branch)["properties"])["kind"])["const"]
        assert isinstance(kind, str)
        kinds.add(kind)
    assert kinds == {
        "module_path",
        "symbol",
        "import",
        "entrypoint",
        "config",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        ("code_map_query", {"operation": "query", "selector": "x" * 513}),
        (
            "code_map_query",
            {"operation": "path", "selector": "function:source", "selector_to": "x" * 513},
        ),
        ("code_map_explain", {"selector": "x" * 513}),
        ("code_map_inspect", {"selector": "x" * 513}),
        ("code_map_impact", {"selector": "x" * 513}),
    ],
)
async def test_real_fastmcp_rejects_overlong_code_map_selectors_before_workspace_resolution(
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
    arguments: dict[str, str],
) -> None:
    from fastmcp import Client, FastMCP
    from fastmcp.exceptions import ToolError

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    def unexpected_workspace_resolution() -> object:
        pytest.fail("selector validation must run before workspace resolution")

    monkeypatch.setattr(code_map_service, "_workspace", unexpected_workspace_resolution)
    mcp = FastMCP("cu488-selector-bounds")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        with pytest.raises(ToolError):
            await client.call_tool(tool_name, arguments)


@pytest.mark.asyncio
async def test_real_discovery_backend_serializes_closed_response_through_mcp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    write_test_file(
        tmp_path,
        "services/demo/owner.py",
        "def lifecycle_schema_preflight() -> None: pass\n",
    )
    cache = tmp_path / ".cache"
    database = cache / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    workspace = LocalWorkspace(
        root=tmp_path, workspace_root=tmp_path, cache_dir=cache, workspace_id="workspace-real"
    )
    monkeypatch.setattr(code_map_service, "_workspace", lambda: workspace)
    mcp = FastMCP("cu488-real")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        called = await client.call_tool(
            "code_map_query",
            {
                "operation": "discover",
                "query_text": "lifecycle schema preflight",
                "match_mode": "all",
                "component": "services/demo",
                "path_prefix": "services/demo",
                "source_class": "production",
                "cursor": None,
                "limit": 10,
                "refresh": "never",
            },
        )
    assert called.structured_content is not None
    result = called.structured_content["result"]["result"]
    assert set(result) == {
        "candidates",
        "total",
        "page_state",
        "next_cursor",
        "truncated",
        "index_fingerprint",
        "corpus_status",
        "incomplete_reasons",
    }
    assert result["candidates"]
    assert set(result["candidates"][0]) == {
        "public_node_id",
        "selector",
        "kind",
        "name",
        "qualname",
        "path",
        "line",
        "source_class",
        "bm25_score_micros",
        "match_reasons",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ("summary", "candidates", "audit"))
async def test_real_fastmcp_doctor_returns_unchecked_readable_v1_results(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: Literal["summary", "candidates", "audit"],
) -> None:
    """Doctor reads a valid v1 snapshot without capturing source or enqueuing work."""
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import code_map_currentness

    write_test_file(tmp_path, "services/demo/owner.py", "def owner() -> None: pass\n")
    cache = tmp_path / ".cache"
    index_builder.build(tmp_path, cache / "code-map.sqlite", force=True)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-doctor",
    )

    def source_capture_must_not_run(*_args: object, **_kwargs: object) -> tuple[str, str]:
        raise AssertionError("refresh=never must not capture source")

    def enqueue_must_not_run(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("refresh=never must not enqueue")

    monkeypatch.setattr(code_map_currentness, "source_revision", source_capture_must_not_run)
    monkeypatch.setattr(code_map_currentness, "try_enqueue_code_map_refresh", enqueue_must_not_run)
    monkeypatch.setattr(code_map_service, "_workspace", lambda: workspace)
    mcp = FastMCP("doctor-state-separation")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        called = await client.call_tool(
            "code_map_query",
            {"operation": "doctor", "mode": mode, "refresh": "never"},
        )

    assert called.structured_content is not None
    envelope = json_object(called.structured_content)["result"]
    response = validate_doctor_response(envelope)
    assert response.operation == "doctor"
    assert response.result_available is True
    if response.status == "ready":
        assert response.index_state == "unchecked"
        assert response.evidence_currentness == "unchecked_source"
    else:
        assert response.index_state == "stale"
        assert response.evidence_currentness == "unchecked_source"


@pytest.mark.asyncio
async def test_real_mcp_explain_propagates_runtime_profile_to_composed_queries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    write_test_file(
        tmp_path,
        "services/demo/runtime.py",
        """
        def target() -> None:
            return None

        def caller() -> None:
            target()
        """,
    )
    write_test_file(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        """
        from services.demo.runtime import target

        def test_target() -> None:
            target()
        """,
    )
    cache = tmp_path / ".cache"
    index_builder.build(tmp_path, cache / "code-map.sqlite", force=True)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-explain-profile",
    )
    monkeypatch.setattr(code_map_service, "_workspace", lambda: workspace)
    mcp = FastMCP("cu488-explain-profile")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        called = await client.call_tool(
            "code_map_query",
            {
                "operation": "explain",
                "selector": "function:target",
                "depth": 2,
                "profile": "runtime",
                "refresh": "never",
            },
        )

    assert called.structured_content is not None
    result = called.structured_content["result"]["result"]
    assert result["impact"]["analysis"]["profile"] == "runtime"
    assert set(result["neighbors"]["edge_kinds"]) <= {
        "calls",
        "calls_rpc",
        "handles",
        "imports",
        "references",
    }
    assert result["slice"]["group_counts"]["tests"] == 0


@pytest.mark.asyncio
async def test_inspect_returns_digest_verified_bounded_source_and_direct_tests(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    write_test_file(
        tmp_path,
        "services/demo/runtime.py",
        """
        def marker(function):
            return function

        @marker
        def target(value: int) -> int:
            def increment(inner: int) -> int:
                return inner + 1

            return increment(value)

        def caller() -> int:
            return target(1)
        """,
    )
    write_test_file(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        """
        from services.demo.runtime import caller, target

        def _target_helper() -> int:
            return target(1)

        def test_target() -> None:
            assert target(1) == 2

        def test_target_through_helper() -> None:
            assert _target_helper() == 2

        def test_caller() -> None:
            assert caller() == 2
        """,
    )
    cache = tmp_path / ".cache"
    index_builder.build(tmp_path, cache / "code-map.sqlite", force=True)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-inspect",
    )
    monkeypatch.setattr(code_map_service, "_workspace", lambda: workspace)
    mcp = FastMCP("inspect-symbol")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        called = await client.call_tool(
            "code_map_inspect",
            {
                "selector": "function:target",
                "context_lines": 1,
                "refresh": "never",
            },
        )

    assert called.structured_content is not None
    result = called.structured_content["result"]["result"]
    assert result["symbol"]["qualname"].endswith(".target")
    assert result["source"]["content"].lstrip().startswith("@marker")
    assert "def target(value: int) -> int:" in result["source"]["content"]
    assert "def increment(inner: int) -> int:" in result["source"]["content"]
    assert "def caller" not in result["source"]["content"]
    assert len(result["source"]["digest"]) == 64
    assert {item["name"] for item in result["tests"]} == {"_target_helper", "test_target"}
    assert {item["test"]["name"] for item in result["indirect_tests"]} == {
        "test_caller",
        "test_target_through_helper",
    }
    assert result["indirect_test_count"] == 2
    assert result["indirect_tests_truncated"] is False
    indirect_paths = {item["test"]["name"]: item for item in result["indirect_tests"]}
    assert indirect_paths["test_caller"]["hops"] == 2
    assert indirect_paths["test_target_through_helper"]["hops"] == 2
    assert all("id" not in node for item in result["indirect_tests"] for node in item["path"])
    assert [edge["kind"] for edge in indirect_paths["test_caller"]["edges"]] == [
        "tests",
        "calls",
    ]
    assert [edge["kind"] for edge in indirect_paths["test_target_through_helper"]["edges"]] == [
        "calls",
        "tests",
    ]
    assert not ({"contains", "defines", "owns"} & {item["kind"] for item in result["incoming"]})
    assert not ({"contains", "defines", "owns"} & {item["kind"] for item in result["outgoing"]})
    assert any(item["evidence"].endswith(".target") for item in result["incoming"])
