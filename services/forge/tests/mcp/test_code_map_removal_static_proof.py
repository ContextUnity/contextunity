from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.core.narrowing import as_json_dict_list
from contextunity.core.types import JsonValue
from pydantic import ValidationError
from support.code_map_logical_relations import seed_canonical_git, write_test_file

from contextunity.forge.workspace import removal_proof
from contextunity.forge.workspace.code_map_response import budget_code_map_result
from contextunity.forge.workspace.contracts import RemovalProofRequest, RemovalProofResponse
from contextunity.forge.workspace.exceptions import LocalEvidenceInvariantError


def stable_worktree_fingerprint(_root: Path) -> str:
    """Provide the stable generation required by static-proof tests."""
    return "f" * 64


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


@pytest.mark.asyncio
async def test_removal_tool_failure_is_sanitized_and_config_gated(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:

    from fastmcp.exceptions import ToolError

    from contextunity.forge.config import ForgeConfig
    from contextunity.forge.mcp.capacity import (
        CapacitySettings,
        McpCapacityAdmission,
    )
    from contextunity.forge.workspace import service as tools

    settings = CapacitySettings(
        runtime_dir=tmp_path / "mcp-runtime" / "removal-tool",
        global_limit=1,
        heavy_limit=1,
        long_poll_limit=1,
    )

    def capacity_settings_from_config(_config: ForgeConfig) -> CapacitySettings:
        return settings

    monkeypatch.setattr(
        CapacitySettings,
        "from_config",
        staticmethod(capacity_settings_from_config),
    )

    from contextunity.forge.mcp import server

    def explode(
        baseline_revision: str,
        corpus_paths: list[str],
        forbidden: list[dict[str, str]],
    ) -> dict[str, object]:
        del baseline_revision, corpus_paths, forbidden
        raise RuntimeError("secret removal detail")

    monkeypatch.setattr(tools, "code_map_prove_removal", explode)
    monkeypatch.setattr(
        server, "_get_forge_config", lambda: SimpleNamespace(workspace_tools_enabled=True)
    )
    admission = McpCapacityAdmission(settings)
    admission.initialize()
    monkeypatch.setattr(server, "_capacity_admission", admission)
    local = server.create_local_mcp()
    with pytest.raises(ToolError) as captured:
        await local.call_tool(
            "code_map_prove_removal",
            {
                "baseline_revision": "a" * 40,
                "corpus_paths": ["extensions/commerce/src"],
                "forbidden": [
                    {
                        "kind": "module_path",
                        "value": "legacy.module",
                        "replacement": "replacement.module",
                    }
                ],
            },
        )
    assert str(captured.value) == "Error calling tool 'code_map_prove_removal'"
    assert "secret removal detail" not in str(captured.value)

    monkeypatch.setattr(
        server, "_get_forge_config", lambda: SimpleNamespace(workspace_tools_enabled=False)
    )
    disabled = server.create_local_mcp()
    assert "code_map_prove_removal" not in {tool.name for tool in await disabled.list_tools()}


@pytest.mark.parametrize("changed_dimension", ["graph", "residual", "git", "replacement"])
def test_static_removal_rejects_temporal_mutation_in_every_dimension(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    changed_dimension: str,
) -> None:
    write_test_file(tmp_path, "extensions/commerce/src/replacement/module.py", "")
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce/src"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    dimensions = ("graph", "residual", "git", "replacement")
    fingerprints: list[str] = []
    for dimension in dimensions:
        fingerprints.extend(["a" * 64, "b" * 64 if dimension == changed_dimension else "a" * 64])
    observed = iter(fingerprints)

    def observed_worktree_fingerprint(_root: Path) -> str:
        return next(observed)

    monkeypatch.setattr(removal_proof, "worktree_fingerprint", observed_worktree_fingerprint)

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "unresolved"
    changed = next(item for item in result.dimensions if item.name == changed_dimension)
    assert changed.status == "fingerprint_changed"
    assert list(observed) == [], "checker skipped a per-dimension fingerprint fence"


def test_static_removal_rejects_unavailable_public_worktree_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable_worktree_fingerprint(_root: Path) -> str:
        raise LocalEvidenceInvariantError("Removal proof worktree fingerprint is unavailable")

    monkeypatch.setattr(removal_proof, "worktree_fingerprint", unavailable_worktree_fingerprint)
    write_test_file(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    with pytest.raises(LocalEvidenceInvariantError, match="fingerprint is unavailable"):
        removal_proof.prove_removal(tmp_path, request)


def test_static_removal_resolves_commerce_relative_imports_before_identity_comparison(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legacy = "extensions/commerce/src/contextunity/commerce/mcp/tools/matching.py"
    consumer = "extensions/commerce/src/contextunity/commerce/mcp/tools/consumer.py"
    replacement = "extensions/commerce/src/contextunity/commerce/mcp/tools/replacement.py"
    write_test_file(tmp_path, legacy, "def legacy() -> None: pass\n")
    write_test_file(tmp_path, consumer, "from .matching import legacy\n")
    git = seed_canonical_git(tmp_path, monkeypatch)
    baseline = git.head
    (tmp_path / legacy).unlink()
    write_test_file(tmp_path, replacement, "def replacement() -> None: pass\n")
    request = removal_request(
        baseline_revision=baseline,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "contextunity.commerce.mcp.tools.matching.py",
                "replacement_selector": "module:contextunity.commerce.mcp.tools.replacement",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    graph_findings = [item for item in result.findings if item.dimension == "graph"]
    assert result.outcome == "unresolved"
    assert [(item.path, item.evidence) for item in graph_findings] == [
        (consumer, "contextunity.commerce.mcp.tools.matching")
    ]


def test_static_removal_replacement_requires_exact_repository_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    write_test_file(
        tmp_path,
        "extensions/commerce/src/comment.py",
        "# replacement.module is mentioned, but no replacement package exists\n",
    )
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "replacement_unproven"
    assert result.replacements[0].status == "unresolved"


@pytest.mark.parametrize("extra", [{"command": "git status"}, {"test_argv": ["pytest"]}])
def test_removal_request_rejects_model_only_extra_fields(extra: dict[str, object]) -> None:
    payload: dict[str, object] = {
        "baseline_revision": "a" * 40,
        "corpus_paths": ["extensions/commerce/src"],
        "forbidden": [
            {
                "kind": "symbol",
                "value": "legacy",
                "replacement_selector": "symbol:replacement",
            }
        ],
    }
    payload.update(extra)
    with pytest.raises(ValidationError):
        RemovalProofRequest.model_validate(payload)


@pytest.mark.parametrize(
    ("outcome", "dimension", "status", "counts", "is_truncated"),
    [
        ("not_found_in_graph", "graph", "not_found", (0, 0, 0), False),
        ("incomplete_corpus", "residual", "incomplete", (1, 1, 1), False),
        ("truncated", "residual", "truncated", (0, 0, 0), True),
        ("replacement_unproven", "replacement", "unresolved", (0, 0, 0), False),
    ],
)
def test_every_incomplete_static_outcome_blocks_absence_proof(
    outcome: str,
    dimension: str,
    status: str,
    counts: tuple[int, int, int],
    is_truncated: bool,
) -> None:
    excluded, generated, parse_failed = counts
    payload = {
        "outcome": outcome,
        "baseline_revision": "a" * 40,
        "worktree_fingerprint": "f" * 64,
        "corpus_fingerprint": "c" * 64,
        "dimensions": [
            {
                "name": name,
                "status": status if name == dimension else "passed",
                "finding_count": 1 if name == dimension else 0,
            }
            for name in ("graph", "residual", "git", "replacement")
        ],
        "findings": [{"dimension": dimension, "kind": dimension, "value": "bounded evidence"}],
        "replacements": [],
        "excluded_count": excluded,
        "generated_count": generated,
        "parse_failed_count": parse_failed,
        "truncated": is_truncated,
    }
    response = RemovalProofResponse.model_validate(payload)
    assert response.outcome == outcome
    assert response.outcome != "static_absence_proven"
    with pytest.raises(ValidationError):
        RemovalProofResponse.model_validate({**payload, "outcome": "static_absence_proven"})


def test_removal_response_budget_prunes_complete_records_and_types_truncation() -> None:
    findings: list[JsonValue] = [
        {
            "dimension": "residual",
            "kind": "module_path",
            "value": f"legacy.{index}",
            "path": f"extensions/commerce/{index}.py",
            "line": index + 1,
            "evidence": "x" * 400,
        }
        for index in range(1000)
    ]
    result = budget_code_map_result(
        {
            "outcome": "unresolved",
            "baseline_revision": "a" * 40,
            "worktree_fingerprint": "f" * 64,
            "corpus_fingerprint": "c" * 64,
            "dimensions": [
                {
                    "name": name,
                    "status": "failed" if name == "residual" else "passed",
                    "finding_count": len(findings) if name == "residual" else 0,
                }
                for name in ("graph", "residual", "git", "replacement")
            ],
            "findings": findings,
            "replacements": [],
            "excluded_count": 0,
            "generated_count": 0,
            "parse_failed_count": 0,
            "truncated": False,
        },
        item_limit=1000,
    )
    budgeted_findings = as_json_dict_list(result.get("findings"))
    result["dimensions"] = [
        {
            "name": name,
            "status": "truncated" if name == "residual" else "passed",
            "finding_count": len(budgeted_findings) if name == "residual" else 0,
        }
        for name in ("graph", "residual", "git", "replacement")
    ]
    response = RemovalProofResponse.model_validate(result)
    assert response.outcome == "truncated" and response.truncated is True
    assert len(json.dumps(result, ensure_ascii=False).encode()) <= 512 * 1024
    response_findings = as_json_dict_list(response.model_dump(mode="json").get("findings"))
    assert 0 < len(response_findings) < len(findings)
    assert response_findings == findings[: len(response_findings)]
