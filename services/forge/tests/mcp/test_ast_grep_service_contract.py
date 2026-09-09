"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import pytest
from support.workspace_mcp_fixtures import (
    build_code_map_for_test,
)

from contextunity.forge.workspace import service
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceUnavailableError,
)
from contextunity.forge.workspace.service import ast_grep_search

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_ast_grep_default_paths_skip_absent_optional_roots(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = workspace / "services/demo/example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def trigger() -> None:\n    target()\n",
        encoding="utf-8",
    )
    build_code_map_for_test(service)

    result = ast_grep_search(construct="call", name="target", language="python", limit=1)

    assert result.paths == ["services"]
    assert result.match_count == 1
    assert result.truncated is False
    assert result.matches[0].path == "services/demo/example.py"
    assert result.matches[0].text == "target()"
    assert result.matches[0].symbol is not None
    assert result.matches[0].symbol.path == "services/demo/example.py"
    assert result.matches[0].symbol.selector == "function:services.demo.example.trigger"
    assert result.matches[0].symbol.kind == "function"
    assert result.matches[0].symbol.name == "trigger"
    assert result.matches[0].symbol.qualname == "services.demo.example.trigger"
    assert result.matches[0].symbol.line == 1
    assert result.matches[0].symbol.end_line == 2


def test_ast_grep_searches_root_integration_tests(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = workspace / "tests/integration_inproc/test_runtime.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def test_runtime() -> None:\n    target()\n",
        encoding="utf-8",
    )
    build_code_map_for_test(service)

    result = ast_grep_search(
        construct="call",
        name="target",
        language="python",
        paths=["tests/integration_inproc"],
    )

    assert result.paths == ["tests/integration_inproc"]
    assert result.match_count == 1
    assert result.matches[0].path == "tests/integration_inproc/test_runtime.py"
    assert result.matches[0].symbol is not None
    assert result.matches[0].symbol.name == "test_runtime"


def test_ast_grep_stops_broad_output_after_caller_limit(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = workspace / "services/demo/example.py"
    source.parent.mkdir(parents=True)
    source.write_text("target()\n" * 10_000, encoding="utf-8")

    result = ast_grep_search(
        construct="call",
        name="target",
        language="python",
        paths=["services/demo"],
        limit=1,
    )

    assert result.match_count == 1
    assert result.truncated is True


@pytest.mark.parametrize(
    ("path", "symlink_kind", "error_match"),
    [
        ("../outside.py", None, "workspace-relative"),
        ("services/demo/node_modules/source.py", None, "allowlist"),
        ("services/demo/alias.py", "leaf", "symlink"),
        ("services/demo/source.py", "intermediate", "symlink"),
    ],
)
def test_ast_grep_rejects_unsafe_paths_before_starting_subprocess(
    path: str,
    symlink_kind: Literal["leaf", "intermediate"] | None,
    error_match: str,
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if symlink_kind == "leaf":
        source = workspace / "services" / "demo" / "source.py"
        source.parent.mkdir(parents=True)
        source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
        (source.parent / "alias.py").symlink_to(source)
    elif symlink_kind == "intermediate":
        target = workspace / "services" / "real-demo"
        target.mkdir(parents=True)
        (target / "source.py").write_text(
            "def sample() -> str:\n    return 'ok'\n", encoding="utf-8"
        )
        (workspace / "services" / "demo").symlink_to(target, target_is_directory=True)

    with pytest.raises(LocalEvidenceInvalidArgumentError, match=error_match):
        ast_grep_search(
            pattern="def $NAME($$$) -> $TYPE: $$$",
            language="python",
            paths=[path],
        )


def test_ast_grep_broad_root_prunes_blocked_dependencies_and_keeps_shield_source(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shield_source = workspace / "services/shield/src/contextunity/shield/secrets/backend.py"
    shield_source.parent.mkdir(parents=True)
    shield_source.write_text("def load_secret() -> str:\n    return 'redacted'\n", encoding="utf-8")
    blocked_dependency = workspace / "services/demo/node_modules/vendor/ignored.py"
    blocked_dependency.parent.mkdir(parents=True)
    blocked_dependency.write_text("def ignored() -> None:\n    return None\n", encoding="utf-8")
    build_code_map_for_test(service)
    result = ast_grep_search(
        pattern="def $NAME($$$) -> $TYPE: $$$",
        language="python",
        paths=["services"],
    )
    assert result.paths == ["services"]
    assert [match.path for match in result.matches] == [str(shield_source.relative_to(workspace))]
    assert not any(match.path.startswith("services/demo/node_modules/") for match in result.matches)


@pytest.mark.parametrize(
    "path_template",
    ["contextunity/services/demo", "worktrees/{worktree}/services/demo"],
)
def test_ast_grep_normalizes_known_checkout_prefixes(
    path_template: str,
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = workspace / "services/demo/example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    build_code_map_for_test(service)

    result = ast_grep_search(
        pattern="def $NAME($$$) -> $TYPE: $$$",
        language="python",
        paths=[path_template.format(worktree=workspace.name)],
    )

    assert result.paths == ["services/demo"]
    assert result.matches[0].path == "services/demo/example.py"


def test_ast_grep_rejects_foreign_worktree_prefix(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="trusted checkout"):
        ast_grep_search(
            pattern="def $NAME($$$): $$$",
            language="python",
            paths=["worktrees/other/services/demo"],
        )


def test_ast_grep_enforces_aggregate_file_bound_across_roots(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = workspace / "services" / "demo"
    source.mkdir(parents=True)
    for index in range(4_097):
        file = source / f"example_{index}.py"
        file.write_text("def sample() -> None:\n    return None\n", encoding="utf-8")

    with pytest.raises(LocalEvidenceUnavailableError, match="file bound"):
        ast_grep_search(
            pattern="def $NAME($$$): $$$",
            language="python",
            paths=["services/demo"],
        )


def test_ast_grep_returns_bounded_structural_matches(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    build_code_map_for_test(service)

    result = ast_grep_search(
        pattern="def $NAME($$$) -> $TYPE: $$$",
        language="python",
        paths=["services/demo"],
    )

    assert result.match_count == 1
    assert result.matches[0].path == "services/demo/example.py"


@pytest.mark.parametrize(
    ("language", "filename", "source"),
    [
        (
            "javascript",
            "example.js",
            "function publish() {\n  return 'ok';\n}\n",
        ),
        (
            "typescript",
            "example.ts",
            "function publish(): string {\n  return 'ok';\n}\n",
        ),
    ],
)
def test_ast_grep_searches_public_javascript_and_typescript_sources(
    language: Literal["javascript", "typescript"],
    filename: str,
    source: str,
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_path = workspace / "services" / "demo" / filename
    source_path.parent.mkdir(parents=True)
    source_path.write_text(source, encoding="utf-8")
    build_code_map_for_test(service)

    result = ast_grep_search(
        construct="function",
        name="publish",
        language=language,
        paths=["services/demo"],
    )

    assert result.language == language
    assert result.paths == ["services/demo"]
    assert result.match_count == 1
    assert result.truncated is False
    assert result.matches[0].path == f"services/demo/{filename}"
    assert result.matches[0].text.startswith("function publish")


def test_ast_grep_construct_enriches_match_with_smallest_current_symbol(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        """
def audit_trace(function):
    return function

@audit_trace
def publish(client, event_name: str) -> None:
    client.publish_event(event_name)

class Publisher:
    pass
""".lstrip(),
        encoding="utf-8",
    )
    build_code_map_for_test(service)

    result = ast_grep_search(
        construct="call",
        name="client.publish_event",
        language="python",
        paths=["services/demo"],
    )

    assert result.code_map_index_state == "current"
    assert len(result.index_fingerprint) == 64
    match = result.matches[0]
    assert match.symbol is not None
    assert match.symbol.selector.endswith(".publish")
    assert match.symbol.line == 5
    assert match.symbol.end_line == 6
    function_result = ast_grep_search(
        construct="function",
        name="publish",
        language="python",
        paths=["services/demo"],
    )
    class_result = ast_grep_search(
        construct="class",
        name="Publisher",
        language="python",
        paths=["services/demo"],
    )
    assert function_result.match_count == 1
    assert class_result.match_count == 1


@pytest.mark.asyncio
async def test_ast_grep_public_mcp_serializes_normalized_bounded_match_with_symbol(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        """
def publish(client: object, event_name: str) -> None:
    client.publish_event(event_name)
    client.publish_event(\"ignored\")
""".lstrip(),
        encoding="utf-8",
    )
    build_code_map_for_test(service)
    mcp = FastMCP("ast-grep-public-contract")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        called = await client.call_tool(
            "ast_grep_search",
            {
                "construct": "call",
                "name": "client.publish_event",
                "language": "python",
                "paths": ["contextunity/services/demo"],
                "limit": 1,
            },
        )

    assert called.structured_content is not None
    result = called.structured_content
    assert result["workspace_id"] == service.current_workspace().workspace_id
    assert result["language"] == "python"
    assert result["paths"] == ["services/demo"]
    assert result["match_count"] == 1
    assert result["truncated"] is True
    assert result["code_map_index_state"] == "current"
    assert isinstance(result["index_fingerprint"], str)
    assert len(result["index_fingerprint"]) == 64
    assert result["matches"] == [
        {
            "path": "services/demo/example.py",
            "line": 2,
            "column": 4,
            "end_line": 2,
            "end_column": 36,
            "text": "client.publish_event(event_name)",
            "text_truncated": False,
            "symbol": {
                "selector": "function:services.demo.example.publish",
                "kind": "function",
                "name": "publish",
                "qualname": "services.demo.example.publish",
                "path": "services/demo/example.py",
                "line": 1,
                "end_line": 3,
            },
        }
    ]


def test_ast_grep_rejects_mixed_or_invalid_construct_contract(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="either pattern or construct"):
        ast_grep_search(
            pattern="$X()",
            construct="call",
            name="target",
            language="python",
        )
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="dotted identifier"):
        ast_grep_search(construct="call", name="target()", language="python")


def test_ast_grep_long_match_returns_complete_line_preview(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = workspace / "services" / "demo" / "large.py"
    source.parent.mkdir(parents=True)
    body = "\n".join(f"    field_{index} = {index}" for index in range(30))
    source.write_text(f"class Large:\n{body}\n", encoding="utf-8")
    build_code_map_for_test(service)

    result = ast_grep_search(
        pattern="class $NAME",
        language="python",
        paths=["services/demo/large.py"],
    )

    match = result.matches[0]
    assert match.text_truncated is True
    assert match.text.splitlines() == [
        "class Large:",
        "    field_0 = 0",
        "    field_1 = 1",
        "    field_2 = 2",
        "    field_3 = 3",
        "    field_4 = 4",
        "    field_5 = 5",
        "    field_6 = 6",
        "…",
    ]
