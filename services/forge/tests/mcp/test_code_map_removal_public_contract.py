from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Literal

import pytest
from contextunity.core.narrowing import as_json_dict
from pydantic import ValidationError
from support.canonical_git import CanonicalGit
from support.code_map_logical_relations import write_test_file

from contextunity.forge.workspace import removal_proof
from contextunity.forge.workspace import service as workspace_service
from contextunity.forge.workspace.contracts import (
    RemovalDimension,
    RemovalFinding,
    RemovalForbidden,
    RemovalProofRequest,
    RemovalProofResponse,
    RemovalReplacement,
)

pytest_plugins = ("support.workspace_mcp_fixtures",)


def removal_request(
    *, baseline_revision: str, corpus_paths: list[str], forbidden: list[dict[str, str]]
) -> RemovalProofRequest:
    """Validate JSON-shaped removal-request fixtures at the public boundary."""
    return RemovalProofRequest.model_validate(
        {
            "baseline_revision": baseline_revision,
            "corpus_paths": corpus_paths,
            "forbidden": forbidden,
        }
    )


@pytest.mark.parametrize(
    "forbidden",
    [
        {
            "kind": "symbol",
            "value": "legacy.symbol",
            "replacement_selector": "module:replacement.module",
        },
        {
            "kind": "import_path",
            "value": "legacy.module",
            "replacement_selector": "import:replacement.module",
        },
        {
            "kind": "module_path",
            "value": "legacy.module.py",
            "replacement_selector": "unknown:replacement",
        },
    ],
)
def test_removal_request_rejects_alias_or_kind_mismatched_replacement_selector(
    forbidden: dict[str, str],
) -> None:
    with pytest.raises(ValidationError):
        RemovalProofRequest(
            baseline_revision="a" * 40,
            corpus_paths=["extensions/commerce"],
            forbidden=[RemovalForbidden.model_validate(forbidden)],
        )


@pytest.mark.parametrize(
    ("kind", "replacement_selector"),
    [
        ("module_path", "module:../replacement.module"),
        ("module_path", "module:https://example.invalid/replacement"),
        ("symbol", "symbol:replacement/module.Owner"),
        ("import", "import:replacement..module"),
        ("entrypoint", "entrypoint:../replacement"),
        ("config", "config:https://example.invalid/FEATURE_FLAG"),
    ],
)
def test_removal_request_rejects_external_or_traversal_replacement_selector_tokens(
    kind: str,
    replacement_selector: str,
) -> None:
    with pytest.raises(ValidationError):
        RemovalProofRequest(
            baseline_revision="a" * 40,
            corpus_paths=["extensions/commerce"],
            forbidden=[
                RemovalForbidden.model_validate(
                    {
                        "kind": kind,
                        "value": "legacy.module.py",
                        "replacement_selector": replacement_selector,
                    }
                )
            ],
        )


@pytest.mark.asyncio
async def test_real_fastmcp_exposes_prefix_free_rows_and_derives_selectors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    captured: list[RemovalProofRequest] = []
    expected_response = RemovalProofResponse(
        outcome="unresolved",
        baseline_revision="a" * 40,
        worktree_fingerprint="b" * 64,
        corpus_fingerprint="c" * 64,
        dimensions=[
            RemovalDimension(name="graph", status="failed", finding_count=1),
            RemovalDimension(name="residual", status="passed", finding_count=0),
            RemovalDimension(name="git", status="passed", finding_count=0),
            RemovalDimension(name="replacement", status="passed", finding_count=0),
        ],
        findings=[
            RemovalFinding(
                dimension="graph",
                kind="module_path",
                value="legacy.module",
                path="extensions/commerce/src/consumer.py",
                line=7,
                evidence="legacy.module",
            )
        ],
        replacements=[RemovalReplacement(selector="module:replacement.module", status="resolved")],
        excluded_count=3,
        generated_count=2,
        parse_failed_count=1,
        truncated=False,
    )

    def fake_prove_removal(_root: Path, request: RemovalProofRequest) -> RemovalProofResponse:
        captured.append(request)
        return expected_response

    monkeypatch.setattr(
        workspace_service,
        "current_workspace",
        lambda: SimpleNamespace(root=Path(".")),
    )
    monkeypatch.setattr(workspace_service, "prove_removal", fake_prove_removal)

    mcp = FastMCP("cu488-prefix-free-removal")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        response = await client.call_tool(
            "code_map_prove_removal",
            {
                "baseline_revision": "a" * 40,
                "corpus_paths": ["extensions/commerce"],
                "forbidden": [
                    {
                        "kind": "module_path",
                        "value": "legacy.module",
                        "replacement": "replacement.module",
                    },
                    {
                        "kind": "symbol",
                        "value": "legacy.module.Owner",
                        "replacement": "replacement.module.Owner",
                    },
                    {
                        "kind": "import",
                        "value": "legacy.module",
                        "replacement": "replacement.module",
                    },
                    {
                        "kind": "entrypoint",
                        "value": "legacy-cli",
                        "replacement": "replacement-cli",
                    },
                    {
                        "kind": "config",
                        "value": "legacy.flag",
                        "replacement": "replacement.flag",
                    },
                ],
            },
        )

    assert len(captured) == 1
    assert response.structured_content is not None
    response_model = RemovalProofResponse.model_validate(as_json_dict(response.structured_content))
    assert response_model == expected_response
    request = captured[0]
    assert request.model_dump()["forbidden"] == [
        {
            "kind": "module_path",
            "value": "legacy.module",
            "replacement_selector": "module:replacement.module",
        },
        {
            "kind": "symbol",
            "value": "legacy.module.Owner",
            "replacement_selector": "symbol:replacement.module.Owner",
        },
        {
            "kind": "import",
            "value": "legacy.module",
            "replacement_selector": "import:replacement.module",
        },
        {
            "kind": "entrypoint",
            "value": "legacy-cli",
            "replacement_selector": "entrypoint:replacement-cli",
        },
        {
            "kind": "config",
            "value": "legacy.flag",
            "replacement_selector": "config:replacement.flag",
        },
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "forbidden",
    [
        {"kind": "module_path", "value": "legacy.module"},
        {
            "kind": "module_path",
            "value": "legacy.module.py",
            "replacement": "replacement.module",
        },
        {
            "kind": "module_path",
            "value": "legacy/module.py",
            "replacement": "replacement.module",
        },
        {
            "kind": "module_path",
            "value": "legacy.module.py",
            "replacement": "../replacement.module",
        },
        {
            "kind": "module_path",
            "value": "legacy.module.py",
            "replacement": "https://example.invalid/replacement",
        },
    ],
)
async def test_real_fastmcp_rejects_malformed_public_removal_rows(
    forbidden: dict[str, str],
) -> None:
    from fastmcp import Client, FastMCP
    from fastmcp.exceptions import ToolError

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    mcp = FastMCP("cu488-invalid-removal-row")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        with pytest.raises(ToolError, match="forbidden"):
            await client.call_tool(
                "code_map_prove_removal",
                {
                    "baseline_revision": "a" * 40,
                    "corpus_paths": ["extensions/commerce"],
                    "forbidden": [forbidden],
                },
            )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mutation",
    [
        {"corpus_paths": []},
        {"corpus_paths": [f"path-{index}" for index in range(33)]},
        {"corpus_paths": ["x" * 513]},
        {"corpus_paths": ["/absolute/path"]},
        {"corpus_paths": ["extensions/../escape"]},
        {"forbidden": []},
        {
            "forbidden": [
                {"kind": "symbol", "value": f"legacy_{index}", "replacement": "replacement"}
                for index in range(65)
            ]
        },
        {
            "forbidden": [
                {
                    "kind": "symbol",
                    "value": "x" * 513,
                    "replacement": "replacement",
                }
            ]
        },
        {
            "forbidden": [
                {
                    "kind": "symbol",
                    "value": "legacy",
                    "replacement": "x" * 513,
                }
            ]
        },
    ],
    ids=[
        "corpus-empty",
        "corpus-over-count",
        "corpus-path-over-max",
        "corpus-path-absolute",
        "corpus-path-traversal",
        "forbidden-empty",
        "forbidden-over-count",
        "forbidden-value-over-max",
        "replacement-over-max",
    ],
)
async def test_real_fastmcp_rejects_every_public_removal_request_bound(
    mutation: dict[str, object],
) -> None:
    from fastmcp import Client, FastMCP
    from fastmcp.exceptions import ToolError

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    payload: dict[str, object] = {
        "baseline_revision": "a" * 40,
        "corpus_paths": ["extensions/commerce/src"],
        "forbidden": [
            {
                "kind": "symbol",
                "value": "legacy",
                "replacement": "replacement",
            }
        ],
    }
    payload.update(mutation)
    mcp = FastMCP("cu488-removal-request-bounds")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        with pytest.raises(ToolError):
            await client.call_tool("code_map_prove_removal", payload)


def _complete_removal_response_payload() -> dict[str, object]:
    return {
        "outcome": "static_absence_proven",
        "baseline_revision": "a" * 40,
        "worktree_fingerprint": "b" * 64,
        "corpus_fingerprint": "c" * 64,
        "dimensions": [
            {"name": name, "status": "passed", "finding_count": 0}
            for name in ("graph", "residual", "git", "replacement")
        ],
        "findings": [],
        "replacements": [{"selector": "module:replacement.module", "status": "resolved"}],
        "excluded_count": 0,
        "generated_count": 0,
        "parse_failed_count": 0,
        "truncated": False,
    }


@pytest.mark.parametrize(
    "dimensions",
    [
        [
            {"name": name, "status": "passed", "finding_count": 0}
            for name in ("graph", "residual", "git")
        ],
        [
            {"name": name, "status": "passed", "finding_count": 0}
            for name in ("graph", "residual", "git", "replacement", "graph")
        ],
    ],
    ids=["missing-required-dimension", "duplicate-required-dimension"],
)
def test_removal_response_requires_each_proof_dimension_once(
    dimensions: list[dict[str, object]],
) -> None:
    payload = _complete_removal_response_payload()
    payload["dimensions"] = dimensions

    with pytest.raises(ValidationError):
        RemovalProofResponse.model_validate(payload)


@pytest.mark.parametrize(
    ("dimensions", "findings"),
    [
        (
            [
                {"name": "graph", "status": "failed", "finding_count": 1},
                *[
                    {"name": name, "status": "passed", "finding_count": 0}
                    for name in ("residual", "git", "replacement")
                ],
            ],
            [],
        ),
        (
            [
                {"name": name, "status": "passed", "finding_count": 0}
                for name in ("graph", "residual", "git", "replacement")
            ],
            [{"dimension": "graph", "kind": "symbol", "value": "legacy.Owner"}],
        ),
    ],
    ids=["declared-count-exceeds-findings", "finding-not-declared"],
)
def test_removal_response_reconciles_dimension_counts_with_findings(
    dimensions: list[dict[str, object]],
    findings: list[dict[str, str]],
) -> None:
    payload = _complete_removal_response_payload()
    payload["outcome"] = "unresolved"
    payload["dimensions"] = dimensions
    payload["findings"] = findings

    with pytest.raises(ValidationError, match="finding counts"):
        RemovalProofResponse.model_validate(payload)


@pytest.mark.parametrize(
    "mutation",
    [
        {"truncated": True},
        {"excluded_count": 1},
        {"generated_count": 1},
        {"parse_failed_count": 1},
        {
            "dimensions": [
                {"name": "graph", "status": "failed", "finding_count": 1},
                *[
                    {"name": name, "status": "passed", "finding_count": 0}
                    for name in ("residual", "git", "replacement")
                ],
            ],
            "findings": [{"dimension": "graph", "kind": "symbol", "value": "legacy.Owner"}],
        },
        {"replacements": [{"selector": "module:replacement.module", "status": "unresolved"}]},
        {"replacements": []},
        {
            "dimensions": [
                {"name": "graph", "status": "failed", "finding_count": 0},
                *[
                    {"name": name, "status": "passed", "finding_count": 0}
                    for name in ("residual", "git", "replacement")
                ],
            ]
        },
    ],
    ids=[
        "truncated",
        "excluded-corpus",
        "generated-corpus",
        "parse-failed-corpus",
        "finding",
        "replacement",
        "missing-replacement",
        "failed-dimension",
    ],
)
def test_static_absence_requires_complete_consistent_evidence(mutation: dict[str, object]) -> None:
    payload = _complete_removal_response_payload()
    payload.update(mutation)

    with pytest.raises(ValidationError, match="complete clean evidence"):
        RemovalProofResponse.model_validate(payload)


@pytest.mark.asyncio
async def test_fastmcp_removal_input_schema_bounds_identity_rows() -> None:
    from fastmcp import FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    mcp = FastMCP("cu488-removal-schema-bounds")
    workspace_tools.register(mcp)
    tool = await mcp.get_tool("code_map_prove_removal")
    assert tool is not None
    definitions = as_json_dict(as_json_dict(tool.parameters)["$defs"])
    for definition in definitions.values():
        properties = as_json_dict(as_json_dict(definition)["properties"])
        for name in ("value", "replacement"):
            assert as_json_dict(properties[name])["maxLength"] == 512


@pytest.mark.asyncio
async def test_public_removal_fingerprint_tracks_real_temp_corpus_mutation(
    workspace: Path,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    write_test_file(workspace, "corpus/src/legacy/module.py", "VALUE = 'legacy'\n")
    write_test_file(workspace, "corpus/src/replacement/module.py", "VALUE = 'one'\n")
    git = CanonicalGit.at(workspace)
    git.setup("add", "-A")
    git.setup("commit")
    baseline_revision = git.head
    (workspace / "corpus" / "src" / "legacy" / "module.py").unlink()

    mcp = FastMCP("cu488-removal-fingerprint")
    workspace_tools.register(mcp)
    arguments = {
        "baseline_revision": baseline_revision,
        "corpus_paths": ["corpus"],
        "forbidden": [
            {
                "kind": "module_path",
                "value": "legacy.module",
                "replacement": "replacement.module",
            }
        ],
    }
    async with Client(mcp) as client:
        first_call = await client.call_tool("code_map_prove_removal", arguments)
        unchanged_call = await client.call_tool("code_map_prove_removal", arguments)
        write_test_file(workspace, "corpus/src/replacement/module.py", "VALUE = 'two'\n")
        mutated_call = await client.call_tool("code_map_prove_removal", arguments)

    assert first_call.structured_content is not None
    assert unchanged_call.structured_content is not None
    assert mutated_call.structured_content is not None
    first = as_json_dict(first_call.structured_content)
    unchanged = as_json_dict(unchanged_call.structured_content)
    mutated = as_json_dict(mutated_call.structured_content)
    assert first["outcome"] == "static_absence_proven"
    assert first["corpus_fingerprint"] == unchanged["corpus_fingerprint"]
    assert first["worktree_fingerprint"] == unchanged["worktree_fingerprint"]
    assert mutated["corpus_fingerprint"] != first["corpus_fingerprint"]


@pytest.mark.parametrize(
    ("kind", "selector", "mode", "expected_status"),
    [
        ("module_path", "module:replacement.module", "missing", "unresolved"),
        ("module_path", "module:replacement.module", "unique", "resolved"),
        ("module_path", "module:replacement.module", "ambiguous", "ambiguous"),
        ("symbol", "symbol:replacement.module.Owner", "missing", "unresolved"),
        ("symbol", "symbol:replacement.module.Owner", "unique", "resolved"),
        ("symbol", "symbol:replacement.module.Owner", "ambiguous", "ambiguous"),
        ("import", "import:replacement.module", "missing", "unresolved"),
        ("import", "import:replacement.module", "unique", "resolved"),
        ("import", "import:replacement.module", "ambiguous", "ambiguous"),
        ("entrypoint", "entrypoint:demo", "missing", "unresolved"),
        ("entrypoint", "entrypoint:demo", "unique", "resolved"),
        ("entrypoint", "entrypoint:demo", "ambiguous", "ambiguous"),
        ("config", "config:FEATURE_FLAG", "missing", "unresolved"),
        ("config", "config:FEATURE_FLAG", "unique", "resolved"),
        ("config", "config:FEATURE_FLAG", "ambiguous", "ambiguous"),
    ],
)
def test_replacement_selector_resolves_zero_one_or_many_for_every_frozen_kind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    selector: str,
    mode: str,
    expected_status: Literal["resolved", "unresolved", "ambiguous"],
) -> None:
    def stable_worktree_fingerprint(_root: Path) -> str:
        return "f" * 64

    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    corpus = "extensions/commerce"
    write_test_file(tmp_path, f"{corpus}/README.md", "bounded corpus\n")
    if mode != "missing":
        if kind in {"module_path", "import"}:
            write_test_file(tmp_path, f"{corpus}/src/replacement/module.py", "value = 1\n")
            if mode == "ambiguous":
                write_test_file(tmp_path, f"{corpus}/src/replacement/module/__init__.py", "")
        elif kind == "symbol":
            write_test_file(
                tmp_path,
                f"{corpus}/src/replacement/module.py",
                "class Owner:\n    pass\n",
            )
            if mode == "ambiguous":
                write_test_file(
                    tmp_path,
                    f"{corpus}/alternate/replacement/module.py",
                    "class Owner:\n    pass\n",
                )
        elif kind == "entrypoint":
            write_test_file(
                tmp_path,
                f"{corpus}/pyproject.toml",
                '[project.scripts]\ndemo = "replacement.module:main"\n',
            )
            if mode == "ambiguous":
                write_test_file(
                    tmp_path,
                    f"{corpus}/setup.cfg",
                    "[options.entry_points]\nconsole_scripts =\n    demo = other.module:main\n",
                )
        else:
            write_test_file(tmp_path, f"{corpus}/config/settings.yaml", "FEATURE_FLAG: true\n")
            if mode == "ambiguous":
                write_test_file(tmp_path, f"{corpus}/config/other.yaml", "FEATURE_FLAG: false\n")

    forbidden_value = {
        "module_path": "legacy.module.py",
        "symbol": "legacy.module.Owner",
        "import": "legacy.module",
        "entrypoint": "legacy-demo",
        "config": "LEGACY_FLAG",
    }[kind]
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=[corpus],
        forbidden=[
            {
                "kind": kind,
                "value": forbidden_value,
                "replacement_selector": selector,
            }
        ],
    )
    result = removal_proof.prove_removal(tmp_path, request)
    assert result.replacements == [RemovalReplacement(selector=selector, status=expected_status)]
