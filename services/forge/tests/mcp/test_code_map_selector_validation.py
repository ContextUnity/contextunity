from __future__ import annotations

import sqlite3
from json import loads
from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict, as_str
from support.code_map_logical_relations import write_test_file
from support.workspace_mcp_fixtures import build_code_map_for_test

from contextunity.forge.workspace.code_map import (
    index_builder,
    index_queries,
)
from contextunity.forge.workspace.code_map_operations import validate_query_parameters
from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_short_rpc_selector_is_ambiguous_across_packaged_and_unpacked_identity(
    tmp_path: Path,
) -> None:
    write_test_file(
        tmp_path,
        "packages/core/protos/unpacked.proto",
        """
        syntax = "proto3";
        message Request {}
        message Response {}
        service DemoService { rpc Ping(Request) returns (Response); }
        """,
    )
    write_test_file(
        tmp_path,
        "packages/core/protos/packaged.proto",
        """
        syntax = "proto3";
        package alpha;
        message Request {}
        message Response {}
        service DemoService { rpc Ping(Request) returns (Response); }
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        short = index_queries.resolve_selector(connection, "rpc:DemoService.Ping")
        packaged = index_queries.resolve_selector(connection, "rpc:alpha.DemoService.Ping")
        impact = index_queries.impact(
            connection,
            "rpc:DemoService.Ping",
            depth=1,
            limit=20,
            view="summary",
            profile="contract",
        )

    assert len(short) == 2
    assert len(set(short)) == 2
    assert len(packaged) == 1
    from contextunity.core.narrowing import as_json_dict, as_str

    assert as_str(as_json_dict(impact.get("resolution")).get("status")) == "ambiguous"
    assert impact["levels"] == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("match_mode", "any"),
        ("component", "services/forge"),
        ("path_prefix", "services/forge"),
        ("source_class", "production"),
        ("cursor", "opaque"),
    ],
)
def test_non_discover_operations_reject_every_discovery_only_parameter(
    field: str,
    value: str,
) -> None:
    def validate_doctor(
        *,
        match_mode: str = "all",
        component: str | None = None,
        path_prefix: str | None = None,
        source_class: str | None = None,
        cursor: str | None = None,
    ) -> None:
        validate_query_parameters(
            operation="doctor",
            selector=None,
            selector_to=None,
            depth=None,
            direction=None,
            view=None,
            profile=None,
            with_rationale=None,
            query_text=None,
            match_mode=match_mode,
            component=component,
            path_prefix=path_prefix,
            source_class=source_class,
            cursor=cursor,
            analysis_sql=None,
        )

    with pytest.raises(LocalEvidenceInvalidArgumentError):
        match field:
            case "match_mode":
                validate_doctor(match_mode=value)
            case "component":
                validate_doctor(component=value)
            case "path_prefix":
                validate_doctor(path_prefix=value)
            case "source_class":
                validate_doctor(source_class=value)
            case "cursor":
                validate_doctor(cursor=value)
            case _:
                pytest.fail(f"unsupported discovery parameter: {field}")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation", "selector", "field", "value"),
    [
        ("doctor", None, "query_text", "find selector validation owners"),
        ("neighbors", "function:owner", "component", "services/forge"),
        ("impact", "function:owner", "path_prefix", "services/forge"),
        ("query", "owner", "source_class", "production"),
        ("slice", "function:owner", "cursor", "next-semantic-page"),
    ],
)
async def test_local_mcp_rejects_discovery_filters_for_non_discover_operations(
    workspace: Path,
    operation: str,
    selector: str | None,
    field: str,
    value: str,
) -> None:
    from fastmcp import Client
    from fastmcp.exceptions import ToolError

    from contextunity.forge.mcp import server
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "forge" / "owner.py"
    source.parent.mkdir(parents=True)
    source.write_text("def owner() -> None:\n    pass\n", encoding="utf-8")
    build_code_map_for_test(tools)

    async with Client(server.create_local_mcp()) as client:
        with pytest.raises(ToolError, match=f"{field} is only valid for discover"):
            arguments = {
                "operation": operation,
                field: value,
                "refresh": "never",
            }
            if selector is not None:
                arguments["selector"] = selector
            await client.call_tool(
                "code_map_query",
                arguments,
            )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation", "selector", "field", "value", "expected_message"),
    [
        (
            "neighbors",
            "function:owner",
            "profile",
            "contract",
            "profile is only valid for diff-impact, explain, impact, overview, or path queries",
        ),
    ],
)
async def test_local_mcp_rejects_operation_exclusive_parameters(
    workspace: Path,
    operation: str,
    selector: str,
    field: str,
    value: str,
    expected_message: str,
) -> None:
    from fastmcp import Client
    from fastmcp.exceptions import ToolError

    from contextunity.forge.mcp import server

    async with Client(server.create_local_mcp()) as client:
        with pytest.raises(ToolError) as error:
            await client.call_tool(
                "code_map_query",
                {
                    "operation": operation,
                    "selector": selector,
                    field: value,
                    "refresh": "never",
                },
            )

    error_payload: object = loads(str(error.value))
    assert as_str(as_json_dict(error_payload).get("message")) == expected_message
