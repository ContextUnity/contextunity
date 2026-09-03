from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict, as_json_dict_list, as_str, as_str_list
from contextunity.core.types import JsonDict
from pydantic import ValidationError
from support.canonical_git import CanonicalGit
from support.code_map_logical_relations import write_test_file
from support.workspace_mcp_fixtures import build_code_map_for_test

from contextunity.forge.workspace import service as workspace_service
from contextunity.forge.workspace.contracts import CodeMapDiscoveryResponse

pytest_plugins = ("support.workspace_mcp_fixtures",)


async def public_code_map_result(arguments: dict[str, object]) -> JsonDict:
    """Return a bounded Code Map response through its public FastMCP tool."""
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    mcp = FastMCP("relation-resolution")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        called = await client.call_tool("code_map_query", arguments)
    assert called.structured_content is not None
    return as_json_dict(called.structured_content["result"])


@pytest.mark.asyncio
async def test_qualified_relations_are_typed_and_not_guessed(workspace: Path) -> None:
    write_test_file(
        workspace,
        "services/demo/base.py",
        """
        class HandlerMixin:
            def handle(self) -> None:
                return None
        """,
    )
    write_test_file(
        workspace,
        "services/demo/worker.py",
        """
        from .base import HandlerMixin

        class Worker(HandlerMixin):
            pass

        callback = Worker.handle
        """,
    )
    build_code_map_for_test(workspace_service)

    response = await public_code_map_result(
        {
            "operation": "neighbors",
            "selector": "file:services/demo/worker.py",
            "direction": "both",
            "depth": 2,
            "limit": 20,
            "refresh": "never",
        }
    )
    result = as_json_dict(response.get("result"))
    node_names = {
        as_str(node.get("id")): as_str(node.get("name"))
        for node in as_json_dict_list(result.get("nodes"))
    }
    relations = {
        (
            as_str(edge.get("kind")),
            node_names[as_str(edge.get("src"))],
            node_names[as_str(edge.get("dst"))],
        )
        for edge in as_json_dict_list(result.get("edges"))
    }

    worker_response = await public_code_map_result(
        {
            "operation": "query",
            "selector": "Worker",
            "limit": 20,
            "refresh": "never",
        }
    )
    worker_result = as_json_dict(worker_response.get("result"))
    worker_names = {
        as_str(node.get("id")): as_str(node.get("name"))
        for node in as_json_dict_list(worker_result.get("nodes"))
    }
    worker_relations = {
        (
            as_str(edge.get("kind")),
            worker_names[as_str(edge.get("src"))],
            worker_names[as_str(edge.get("dst"))],
        )
        for edge in as_json_dict_list(worker_result.get("edges"))
    }

    assert any(kind == "imports" and dst == "HandlerMixin" for kind, _, dst in relations)
    assert ("inherits", "Worker", "HandlerMixin") in worker_relations
    assert any(kind == "references" and dst == "handle" for kind, _, dst in relations)


@pytest.mark.asyncio
async def test_wrapper_callable_resolves_but_dynamic_target_has_no_public_edge(
    workspace: Path,
) -> None:
    write_test_file(workspace, "services/demo/alpha.py", "def execute() -> None: pass\n")
    write_test_file(workspace, "services/demo/beta.py", "def execute() -> None: pass\n")
    write_test_file(
        workspace,
        "services/demo/wrapper.py",
        """
        from .alpha import execute as alpha_execute

        def invoke(callback):
            return callback()

        invoke(alpha_execute)

        def dynamic(dispatch, name):
            return getattr(dispatch, name)()
        """,
    )
    build_code_map_for_test(workspace_service)

    response = await public_code_map_result(
        {
            "operation": "neighbors",
            "selector": "file:services/demo/wrapper.py",
            "direction": "both",
            "depth": 2,
            "limit": 20,
            "refresh": "never",
        }
    )
    result = as_json_dict(response.get("result"))
    node_names = {
        as_str(node.get("id")): as_str(node.get("name"))
        for node in as_json_dict_list(result.get("nodes"))
    }
    edges = as_json_dict_list(result.get("edges"))

    assert any(
        as_str(edge.get("kind")) in {"references", "calls"}
        and node_names[as_str(edge.get("dst"))] == "execute"
        and "alpha" in as_str(edge.get("evidence"))
        for edge in edges
    )
    assert not any("getattr" in as_str(edge.get("evidence")) for edge in edges)


@pytest.mark.asyncio
async def test_live_owner_issue_queries_and_closed_incomplete_reasons(workspace: Path) -> None:
    repository = Path(__file__).resolve().parents[4]
    owners = [
        (
            "PostgreSQL schema SQL",
            "services/brain/src/contextunity/brain/storage/postgres/_schema_ddl.py",
            "build_schema_sql",
        ),
        (
            "documentation delete empty source jobs",
            "services/forge/src/contextunity/forge/documentation/execution.py",
            "delete_source",
        ),
        (
            "worker credential isolation brain token",
            "services/worker/src/contextunity/worker/core/brain_token.py",
            "create_brain_client",
        ),
    ]
    for _, relative, _ in owners:
        write_test_file(workspace, relative, (repository / relative).read_text(encoding="utf-8"))
    write_test_file(workspace, "services/demo/broken.py", "def broken(:\n")
    write_test_file(
        workspace,
        "services/demo/generated/client.py",
        "# Generated by protoc\ndef generated_client(): pass\n",
    )
    write_test_file(workspace, "services/demo/node_modules/pruned.py", "def pruned(): pass\n")
    write_test_file(workspace, "services/demo/package-lock.yaml", "lockfileVersion: 3\n")
    build_code_map_for_test(workspace_service)

    last_result: JsonDict | None = None
    for query_text, owner_path, owner_name in owners:
        response = await public_code_map_result(
            {
                "operation": "discover",
                "query_text": query_text,
                "match_mode": "any",
                "source_class": "production",
                "limit": 20,
                "refresh": "never",
            }
        )
        result = as_json_dict(response.get("result"))
        candidate = next(
            item
            for item in as_json_dict_list(result.get("candidates"))
            if as_str(item.get("name")) == owner_name
        )
        assert as_str(candidate.get("path")) == owner_path
        last_result = result

    assert last_result is not None
    assert set(as_str_list(last_result.get("incomplete_reasons"))) == {
        "excluded_files",
        "pruned_directories",
        "parse_errors",
        "generated_excluded",
    }
    with pytest.raises(ValidationError):
        CodeMapDiscoveryResponse.model_validate(
            {**last_result, "incomplete_reasons": ["unknown_reason"]}
        )


@pytest.mark.asyncio
async def test_public_rpc_neighbors_and_unowned_diff_paths_remain_distinct(
    workspace: Path,
) -> None:
    write_test_file(
        workspace,
        "packages/core/protos/demo.proto",
        """
        syntax = "proto3";
        service AlphaService { rpc Fetch(Request) returns (Response); }
        service BetaService { rpc Fetch(Request) returns (Response); }
        message Request {}
        message Response {}
        """,
    )
    client_source = """
        def load(alpha_stub, beta_stub, request):
            alpha_stub.Fetch(request)
            beta_stub.Fetch(request)
    """
    write_test_file(workspace, "services/demo/client.py", client_source)
    git = CanonicalGit.at(workspace)
    git.setup("add", "-A")
    git.setup("commit")
    git.seed_isolated_cli()
    build_code_map_for_test(workspace_service)
    write_test_file(workspace, "services/demo/client.py", f"{client_source}\n# changed\n")
    write_test_file(workspace, "unowned/new-file.py", "VALUE = 1\n")

    alpha_response = await public_code_map_result(
        {
            "operation": "neighbors",
            "selector": "rpc:AlphaService.Fetch",
            "direction": "in",
            "depth": 1,
            "limit": 20,
            "refresh": "never",
        }
    )
    beta_response = await public_code_map_result(
        {
            "operation": "neighbors",
            "selector": "rpc:BetaService.Fetch",
            "direction": "in",
            "depth": 1,
            "limit": 20,
            "refresh": "never",
        }
    )
    unowned_response = await public_code_map_result(
        {
            "operation": "neighbors",
            "selector": "file:unowned/new-file.py",
            "direction": "both",
            "depth": 1,
            "limit": 20,
            "refresh": "never",
        }
    )
    diff_response = await public_code_map_result(
        {
            "operation": "diff-impact",
            "depth": 1,
            "profile": "release",
            "limit": 10,
            "refresh": "never",
        }
    )
    alpha_result = as_json_dict(alpha_response.get("result"))
    beta_result = as_json_dict(beta_response.get("result"))
    unowned_result = as_json_dict(unowned_response.get("result"))
    alpha_names = {
        as_str(node.get("id")): as_str(node.get("qualname"))
        for node in as_json_dict_list(alpha_result.get("nodes"))
    }
    beta_names = {
        as_str(node.get("id")): as_str(node.get("qualname"))
        for node in as_json_dict_list(beta_result.get("nodes"))
    }
    assert any(
        as_str(edge.get("kind")) == "calls_rpc"
        and as_str(edge.get("evidence")) == "alpha_stub.Fetch"
        and alpha_names[as_str(edge.get("dst"))] == "AlphaService.Fetch"
        for edge in as_json_dict_list(alpha_result.get("edges"))
    )
    assert any(
        as_str(edge.get("kind")) == "calls_rpc"
        and as_str(edge.get("evidence")) == "beta_stub.Fetch"
        and beta_names[as_str(edge.get("dst"))] == "BetaService.Fetch"
        for edge in as_json_dict_list(beta_result.get("edges"))
    )
    assert as_str(as_json_dict(unowned_result.get("resolution")).get("status")) == "not_found"
    assert as_json_dict_list(unowned_result.get("edges")) == []
    diff = as_json_dict(diff_response.get("result"))
    changes = as_json_dict_list(diff.get("changes"))
    assert [as_str(item.get("path")) for item in changes] == ["services/demo/client.py"]
    assert diff["changed_path_count"] == 1
