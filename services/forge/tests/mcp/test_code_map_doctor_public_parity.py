"""Public FastMCP doctor response parity."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest
from contextunity.core.types import JsonDict
from pydantic import ValidationError
from support.canonical_git import CanonicalGit
from support.code_map_logical_relations import write_test_file
from support.workspace_mcp_fixtures import configure_workspace_environment

from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map.index_query_relations import require_json_object
from contextunity.forge.workspace.code_map.index_schema import SCHEMA_VERSION


@pytest.mark.asyncio
async def test_real_fastmcp_doctor_audit_returns_ready_unchecked_diagnostics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import service as workspace_service

    CanonicalGit.bind(tmp_path, monkeypatch)
    configure_workspace_environment(tmp_path, monkeypatch)
    write_test_file(
        tmp_path,
        "packages/demo/protos/diagnostics.proto",
        """
        syntax = "proto3";
        package demo;

        service Diagnostics {
          rpc First (Request) returns (Reply);
          rpc Second (Request) returns (Reply);
        }

        message Request {}
        message Reply {}
        """,
    )
    workspace = workspace_service.current_workspace()
    index_builder.build(workspace.root, workspace.cache_dir / "code-map.sqlite", force=True)
    mcp = FastMCP("doctor-missing-fields")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        called = await client.call_tool(
            "code_map_query",
            {"operation": "doctor", "mode": "audit", "limit": 1, "refresh": "never"},
        )

    assert called.structured_content is not None
    response = called.structured_content["result"]
    assert response["status"] == "ready"
    assert response["index_state"] == "unchecked"
    assert response["result_available"] is True
    assert response["evidence_currentness"] == "unchecked_source"
    result = response["result"]
    assert result["truncated"] is True
    assert result["diagnostic_counts"]["rpc_classifications"] == 2
    assert result["omitted_diagnostics"] == {"rpc_classifications": 1}
    classifications = result["rpc_classifications"]
    assert len(classifications) == 1
    missing = classifications[0]
    assert missing["missing"] == ["handler"]
    assert missing["missing_count"] == 3
    assert missing["missing_truncated"] is True


@pytest.mark.asyncio
async def test_registered_fastmcp_doctor_summary_returns_ready_without_source_scan_or_enqueue(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace import service as workspace_service

    CanonicalGit.bind(tmp_path, monkeypatch)
    configure_workspace_environment(tmp_path, monkeypatch)
    write_test_file(tmp_path, "packages/demo/summary.py", "def summary() -> None: pass\n")
    workspace = workspace_service.current_workspace()
    index_builder.build(workspace.root, workspace.cache_dir / "code-map.sqlite", force=True)

    def unexpected_source_scan(*_args: object, **_kwargs: object) -> tuple[str, str]:
        pytest.fail("Doctor must not scan sources")

    def unexpected_enqueue(*_args: object, **_kwargs: object) -> object:
        pytest.fail("Doctor must not enqueue refresh work")

    monkeypatch.setattr(code_map_currentness, "source_revision", unexpected_source_scan)
    monkeypatch.setattr(code_map_currentness, "try_enqueue_code_map_refresh", unexpected_enqueue)
    mcp = FastMCP("doctor-summary")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        called = await client.call_tool(
            "code_map_query", {"operation": "doctor", "refresh": "force"}
        )

    assert called.structured_content is not None
    response = called.structured_content["result"]
    assert response["status"] == "ready"
    assert response["index_state"] == "unchecked"
    assert response["result_available"] is True
    assert response["refreshed"] is False
    assert response["evidence_currentness"] == "unchecked_source"
    result = response["result"]
    assert result["changed_source_paths_status"] == "not_checked"
    assert result["changed_source_paths_completeness"] == "not_checked"
    assert "changed_source_paths" not in result
    assert "changed_source_path_count" not in result
    assert "corpus_hash" not in result
    assert "rpc_classifications" not in result
    index_counts = require_json_object(result["index_counts"], field="index_counts")
    assert index_counts["files"] == 1


def test_doctor_candidates_and_audit_remain_unchecked_diagnostics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as workspace_service

    CanonicalGit.bind(tmp_path, monkeypatch)
    configure_workspace_environment(tmp_path, monkeypatch)
    source = tmp_path / "packages/demo/candidate.py"
    write_test_file(
        tmp_path,
        "packages/demo/candidate.py",
        "def value() -> str:\n    return 'old'\n",
    )
    workspace = workspace_service.current_workspace()
    index_builder.build(workspace.root, workspace.cache_dir / "code-map.sqlite", force=True)
    persisted = source.stat()
    source.write_text("def value() -> str:\n    return 'new'\n", encoding="utf-8")
    os.utime(source, ns=(persisted.st_atime_ns, persisted.st_mtime_ns))

    candidates = workspace_service.code_map_query(
        operation="doctor", mode="candidates", refresh="never"
    )
    audit = workspace_service.code_map_query(operation="doctor", mode="audit", refresh="never")

    for response, status, completeness in (
        (candidates, "git_hint", "git_routing_hint_only"),
        (audit, "metadata_audit", "metadata_candidates_not_currentness_proof"),
    ):
        assert response.status == "ready"
        assert response.index_state == "unchecked"
        assert response.result_available is True
        assert response.evidence_currentness == "unchecked_source"
        assert response.result["changed_source_paths_status"] == status
        assert response.result["changed_source_paths_authority"] == "diagnostic_candidates_only"
        assert response.result["changed_source_paths_completeness"] == completeness
        paths = response.result["changed_source_paths"]
        assert isinstance(paths, list)
    candidate_paths = candidates.result["changed_source_paths"]
    assert isinstance(candidate_paths, list)
    assert "packages/demo/candidate.py" in candidate_paths
    assert audit.result["changed_source_path_count"] == 1
    assert audit.result["changed_source_paths"] == ["packages/demo/candidate.py"]
    assert "current" not in audit.result
    assert "rpc_classifications" in audit.result


def test_public_doctor_rejects_generic_incompatible_persisted_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as workspace_service

    CanonicalGit.bind(tmp_path, monkeypatch)
    configure_workspace_environment(tmp_path, monkeypatch)
    write_test_file(tmp_path, "packages/demo/schema.py", "def schema() -> None: pass\n")
    workspace = workspace_service.current_workspace()
    database = workspace.cache_dir / "code-map.sqlite"
    index_builder.build(workspace.root, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE metadata SET value=? WHERE key='schema_version'", ("incompatible",)
        )
        connection.commit()

    response = workspace_service.code_map_query(operation="doctor", mode="audit", refresh="never")

    assert response.index_state == "invalid"
    assert response.result_available is False
    assert response.result == {
        "status": "stale",
        "database_state": "invalid",
        "refresh_required": True,
        "result_available": False,
        "reason": "incompatible_schema",
    }


def test_v1_manifest_metadata_is_available_to_public_doctor_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as workspace_service

    CanonicalGit.bind(tmp_path, monkeypatch)
    configure_workspace_environment(tmp_path, monkeypatch)
    source = tmp_path / "packages/demo/manifest.py"
    write_test_file(tmp_path, "packages/demo/manifest.py", "def manifest() -> None: pass\n")
    workspace = workspace_service.current_workspace()
    database = workspace.cache_dir / "code-map.sqlite"
    index_builder.build(workspace.root, database, force=True)
    metadata = source.stat()
    with sqlite3.connect(database) as connection:
        schema_row = connection.execute(
            "SELECT value FROM metadata WHERE key='schema_version'"
        ).fetchone()
        manifest_row = connection.execute(
            "SELECT mtime_ns, ctime_ns, size FROM files WHERE path=?",
            ("packages/demo/manifest.py",),
        ).fetchone()

    assert schema_row == (SCHEMA_VERSION,)
    assert manifest_row == (metadata.st_mtime_ns, metadata.st_ctime_ns, metadata.st_size)
    response = workspace_service.code_map_query(operation="doctor", mode="audit", refresh="never")
    assert response.result["changed_source_paths_status"] == "metadata_audit"
    assert response.result["changed_source_path_count"] == 0
    assert response.result["changed_source_paths"] == []


def test_doctor_mode_is_rejected_for_non_doctor_operations() -> None:
    from contextunity.forge.workspace.code_map_operations import validate_query_parameters
    from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError

    with pytest.raises(LocalEvidenceInvalidArgumentError, match="mode is only valid for doctor"):
        validate_query_parameters(
            operation="overview",
            selector=None,
            selector_to=None,
            depth=None,
            direction=None,
            view=None,
            profile=None,
            with_rationale=None,
            mode="summary",
        )


def test_code_map_response_models_reject_mixed_state_combinations() -> None:
    from contextunity.forge.workspace.contracts import (
        CodeMapDoctorUncheckedResult,
        CodeMapQueryResult,
        CodeMapStaleResult,
    )

    doctor: JsonDict = {
        "status": "ready",
        "index_state": "unchecked",
        "result_available": True,
        "workspace_id": "workspace",
        "index_fingerprint": "fingerprint",
        "refreshed": False,
        "operation": "doctor",
        "result": {},
        "evidence_currentness": "unchecked_source",
    }
    with pytest.raises(ValidationError):
        CodeMapDoctorUncheckedResult.model_validate({**doctor, "index_state": "stale"})
    with pytest.raises(ValidationError):
        CodeMapQueryResult.model_validate({**doctor, "index_state": "unchecked"})
    with pytest.raises(ValidationError):
        CodeMapStaleResult.model_validate({**doctor, "status": "stale"})
