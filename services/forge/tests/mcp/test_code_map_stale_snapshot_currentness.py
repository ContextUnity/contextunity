"""Stale-snapshot and currentness ownership tests for Code Map queries."""

from __future__ import annotations

import asyncio
import os
import sqlite3
from pathlib import Path
from typing import Literal

import pytest
from contextunity.core.types import is_json_dict
from support.canonical_git import CanonicalGit
from support.code_map_current_query_bounds import (
    json_object,
    prepare_current_query_workspace,
    verified_query_enqueue,
)

from contextunity.forge.workspace.contracts import CodeMapDoctorUncheckedResult, CodeMapStaleResult
from contextunity.forge.workspace.identity import LocalWorkspace


async def _doctor_response(
    workspace: LocalWorkspace,
    *,
    limit: int = 3,
    mode: Literal["summary", "candidates", "audit"] = "summary",
) -> CodeMapDoctorUncheckedResult | CodeMapStaleResult:
    """Call the registered public FastMCP Doctor seam."""
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    mcp = FastMCP("stale-snapshot-currentness")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        arguments: dict[str, object] = {
            "operation": "doctor",
            "limit": limit,
            "refresh": "never",
        }
        if mode != "summary":
            arguments["mode"] = mode
        called = await client.call_tool("code_map_query", arguments)

    assert called.structured_content is not None
    payload = called.structured_content["result"]
    assert is_json_dict(payload)
    response = (
        CodeMapDoctorUncheckedResult.model_validate(payload)
        if payload.get("status") == "ready"
        else CodeMapStaleResult.model_validate(payload)
    )
    assert response.workspace_id == workspace.workspace_id
    return response


def _prepare_public_query_workspace(workspace: LocalWorkspace) -> LocalWorkspace:
    """Build the minimal persisted Code Map at the public workspace cache location."""
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace.code_map import index_builder

    source = workspace.root / "services/demo/runtime.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> str:\n    return 'current'\n", encoding="utf-8")
    index_builder.build(workspace.root, code_map_currentness.index_database(workspace), force=True)
    return workspace


@pytest.mark.parametrize(
    ("operation", "selector", "depth", "profile"),
    [
        ("doctor", None, None, None),
        ("explain", "function:target", 1, "runtime"),
    ],
)
def test_refresh_never_with_active_certificate_skips_source_revision_and_reads_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    operation: Literal["doctor", "explain"],
    selector: str | None,
    depth: int | None,
    profile: Literal["runtime"] | None,
) -> None:
    """A certificate preserves database fencing without capturing live source."""
    from contextunity.forge.workspace import code_map_currentness, code_map_verification
    from contextunity.forge.workspace.code_map_query import query_code_map

    workspace = prepare_current_query_workspace(tmp_path)
    certificate = asyncio.run(code_map_verification.verify(workspace))

    def unexpected_source_revision(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("refresh=never must not capture source with an active certificate")

    def unexpected_currentness(_workspace: LocalWorkspace, _database: Path) -> bool:
        raise AssertionError("preflight already verified the current generation")

    monkeypatch.setattr(code_map_currentness, "source_revision", unexpected_source_revision)
    monkeypatch.setattr(code_map_currentness, "index_current", unexpected_currentness)
    token = code_map_verification.activate(certificate)
    try:
        response = query_code_map(
            workspace,
            operation=operation,
            selector=selector,
            selector_to=None,
            depth=depth,
            limit=10,
            direction=None,
            view=None,
            profile=profile,
            with_rationale=None,
            refresh="never",
            enqueue_refresh=verified_query_enqueue,
        )
    finally:
        code_map_verification.deactivate(token)

    if operation == "doctor":
        assert response.index_state == "unchecked"
        assert isinstance(response, CodeMapDoctorUncheckedResult)
    else:
        assert response.index_state == "stale"
        assert isinstance(response, CodeMapStaleResult)
    assert response.result_available is True
    assert response.evidence_currentness == "unchecked_source"
    if operation == "explain":
        assert json_object(response.result["resolution"], "resolution")["status"] == "resolved"
    else:
        assert response.result["changed_source_paths_status"] == "not_checked"


def test_refresh_never_reads_stale_snapshot_without_source_fingerprint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kill the mutation that spends stale-read latency hashing the live worktree."""
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace.code_map_query import query_code_map

    workspace = prepare_current_query_workspace(tmp_path)

    def unexpected_source_check(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("refresh=never must not inspect the live source generation")

    monkeypatch.setattr(code_map_currentness, "source_revision", unexpected_source_check)
    monkeypatch.setattr(code_map_currentness, "index_current", unexpected_source_check)
    response = query_code_map(
        workspace,
        operation="explain",
        selector="function:target",
        selector_to=None,
        depth=1,
        limit=10,
        direction=None,
        view=None,
        profile="tests",
        with_rationale=None,
        refresh="never",
        enqueue_refresh=verified_query_enqueue,
    )

    assert response.index_state == "stale"
    assert isinstance(response, CodeMapStaleResult)
    assert response.result_available is True
    assert response.evidence_currentness == "unchecked_source"
    assert json_object(response.result["resolution"], "resolution")["status"] == "resolved"


def test_refresh_never_handles_unavailable_stale_diagnostic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unavailable stale diagnostic remains a typed fail-closed response."""
    from contextunity.forge.jobs.contracts import EnqueueResult
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace.code_map_query import query_code_map
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

    workspace = prepare_current_query_workspace(tmp_path)
    source_revision_calls = 0
    enqueue_calls = 0

    def unexpected_source_revision(*_args: object, **_kwargs: object) -> object:
        nonlocal source_revision_calls
        source_revision_calls += 1
        raise AssertionError("refresh=never must not capture source")

    def unexpected_enqueue(
        workspace: LocalWorkspace, *, force: bool, bypass_debounce: bool = False
    ) -> EnqueueResult:
        del workspace
        del force, bypass_debounce
        nonlocal enqueue_calls
        enqueue_calls += 1
        raise AssertionError("refresh=never must not enqueue refresh work")

    def unavailable_diagnostic(*_args: object, **_kwargs: object) -> object:
        raise LocalEvidenceUnavailableError("stale diagnostic unavailable")

    monkeypatch.setattr(code_map_currentness, "source_revision", unexpected_source_revision)
    monkeypatch.setattr(code_map_currentness, "stale_index_diagnostic", unavailable_diagnostic)

    response = query_code_map(
        workspace,
        operation="query",
        selector="function:target",
        selector_to=None,
        depth=None,
        limit=10,
        direction=None,
        view=None,
        profile=None,
        with_rationale=None,
        refresh="never",
        enqueue_refresh=unexpected_enqueue,
    )

    assert isinstance(response, CodeMapStaleResult)
    assert response.status == "stale"
    assert response.index_state == "stale"
    assert response.result_available is False
    assert response.result == {
        "status": "stale",
        "database_state": "stale",
        "freshness_status": "unavailable",
        "refresh_required": True,
    }
    assert response.refresh_warning_code == "FORGE_LOCAL_EVIDENCE_UNAVAILABLE"
    assert source_revision_calls == 0
    assert enqueue_calls == 0


@pytest.mark.asyncio
async def test_registered_mcp_refresh_never_returns_stale_result_without_source_capture(
    public_workspace: LocalWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The registered local FastMCP route returns stale snapshot evidence without source capture."""
    from contextunity.forge.workspace import code_map_currentness, code_map_service

    workspace = _prepare_public_query_workspace(public_workspace)

    def unexpected_source_revision(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("registered refresh=never must not capture source")

    def unexpected_enqueue(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("registered refresh=never must not enqueue refresh work")

    monkeypatch.setattr(code_map_currentness, "source_revision", unexpected_source_revision)
    monkeypatch.setattr(code_map_service, "_enqueue_code_map_refresh", unexpected_enqueue)

    response = await _doctor_response(workspace)

    assert response.status == "ready"
    assert response.index_state == "unchecked"
    assert response.result_available is True
    assert response.evidence_currentness == "unchecked_source"


@pytest.mark.asyncio
async def test_registered_doctor_summary_is_noncurrent_and_omits_expensive_inventory(
    public_workspace: LocalWorkspace,
) -> None:
    """The default Doctor projection remains a small stale-snapshot diagnostic."""
    workspace = _prepare_public_query_workspace(public_workspace)

    response = await _doctor_response(workspace)

    assert response.evidence_currentness == "unchecked_source"
    assert response.result["changed_source_paths_status"] == "not_checked"
    assert response.result["changed_source_paths_completeness"] == "not_checked"
    assert (
        not {
            "changed_source_paths",
            "source_inventory",
            "snapshot",
            "digest",
            "git",
            "enqueue",
            "rpc_classifications",
        }
        & response.result.keys()
    )


@pytest.mark.asyncio
async def test_registered_doctor_candidates_are_git_hints_not_currentness_claims(
    public_workspace: LocalWorkspace,
) -> None:
    """Candidate mode exposes only eligible Git routing hints through FastMCP."""
    workspace = _prepare_public_query_workspace(public_workspace)
    git = CanonicalGit.at(workspace.root)
    git.setup("add", ".")
    git.setup("commit", "-m", "baseline")
    changed = workspace.root / "services/demo/runtime.py"
    changed.write_text("def target() -> str:\n    return 'candidate'\n", encoding="utf-8")

    response = await _doctor_response(workspace, mode="candidates")

    assert response.evidence_currentness == "unchecked_source"
    assert response.result["changed_source_paths_status"] == "git_hint"
    assert response.result["changed_source_paths_authority"] == "diagnostic_candidates_only"
    assert response.result["changed_source_paths_completeness"] == "git_routing_hint_only"
    assert response.result["changed_source_paths"] == ["services/demo/runtime.py"]
    assert "digest" not in response.result


def test_schema_v1_rejects_legacy_incompatible_cache_before_doctor_can_project_it(
    tmp_path: Path,
) -> None:
    """Schema v1 rejects a legacy incompatible cache before a Doctor query reads its rows."""
    from contextunity.forge.workspace import code_map_currentness

    workspace = prepare_current_query_workspace(tmp_path)
    database = code_map_currentness.index_database(workspace)
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE metadata SET value = '9' WHERE key = 'schema_version'")
        connection.commit()

    _, state, diagnostic = code_map_currentness.stale_index_diagnostic(
        workspace,
        database,
        request=code_map_currentness.QueryRequest(),
    )

    assert state == "invalid"
    assert diagnostic["reason"] == "incompatible_schema"
    assert diagnostic["result_available"] is False


@pytest.mark.asyncio
async def test_stale_doctor_uses_indexed_dirty_sources_as_its_baseline(
    public_workspace: LocalWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Doctor compares source with its index baseline, not an earlier clean Git revision."""
    from contextunity.forge.workspace import (
        code_map_currentness,
        code_map_operations,
        code_map_request,
    )
    from contextunity.forge.workspace.code_map import index_builder

    workspace = _prepare_public_query_workspace(public_workspace)
    runtime = workspace.root / "services/demo/runtime.py"
    removed = workspace.root / "services/demo/removed.py"
    git = CanonicalGit.at(workspace.root)
    git.setup("add", ".")
    git.setup("commit", "-m", "head")
    runtime.write_text("def target() -> str:\n    return 'indexed dirty'\n", encoding="utf-8")
    removed.write_text("def removed() -> None:\n    pass\n", encoding="utf-8")
    index_builder.build(workspace.root, code_map_currentness.index_database(workspace), force=True)

    assert b"services/demo/runtime.py" in git.run(
        workspace.root, "status", "--porcelain=v1", "-z", "--untracked-files=all"
    )

    def unexpected_git_collector(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("stale Doctor source deltas must not use the Git collector")

    monkeypatch.setattr(code_map_request, "collect_changed_set", unexpected_git_collector)
    monkeypatch.setattr(code_map_operations, "collect_changed_set", unexpected_git_collector)

    response = await _doctor_response(workspace)

    assert response.index_state == "unchecked"
    assert response.result_available is True
    assert response.evidence_currentness == "unchecked_source"
    assert response.result["changed_source_paths_status"] == "not_checked"
    assert response.result["changed_source_paths_completeness"] == "not_checked"


@pytest.mark.asyncio
async def test_stale_doctor_projects_snapshot_deltas_and_truncation(
    public_workspace: LocalWorkspace,
) -> None:
    """Doctor reports bounded add, remove, and change deltas through public FastMCP."""
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace.code_map import index_builder

    workspace = _prepare_public_query_workspace(public_workspace)
    runtime = workspace.root / "services/demo/runtime.py"
    removed = workspace.root / "services/demo/removed.py"
    removed.write_text("def removed() -> None:\n    pass\n", encoding="utf-8")
    index_builder.build(workspace.root, code_map_currentness.index_database(workspace), force=True)

    runtime.write_text("def target() -> str:\n    return 'modified'\n", encoding="utf-8")
    removed.unlink()
    added = workspace.root / "services/demo/added.py"
    added.write_text("def added() -> None:\n    pass\n", encoding="utf-8")
    (workspace.root / "services/demo/ignored.txt").write_text("not source\n", encoding="utf-8")
    ignored = workspace.root / "docs/ignored.md"
    ignored.parent.mkdir()
    ignored.write_text("# Not Code Map source\n", encoding="utf-8")

    response = await _doctor_response(workspace, mode="audit")

    assert response.result["changed_source_paths_status"] == "metadata_audit"
    assert response.result["changed_source_paths_authority"] == "diagnostic_candidates_only"
    assert response.result["changed_source_paths"] == [
        "services/demo/added.py",
        "services/demo/removed.py",
        "services/demo/runtime.py",
    ]
    assert response.result["changed_source_path_count"] == 3
    assert response.result["changed_source_paths_truncated"] is False

    truncated = await _doctor_response(workspace, limit=2, mode="audit")

    assert truncated.result["changed_source_paths"] == [
        "services/demo/added.py",
        "services/demo/removed.py",
    ]
    assert truncated.result["changed_source_path_count"] == 3
    assert truncated.result["changed_source_paths_truncated"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("raw_path", ["services//demo.py", "services/./demo.py"])
async def test_stale_doctor_projects_noncanonical_persisted_source_identity_as_unavailable(
    public_workspace: LocalWorkspace, raw_path: str
) -> None:
    """Non-canonical persisted identities cannot become public source deltas."""
    from contextunity.forge.workspace import code_map_currentness

    workspace = _prepare_public_query_workspace(public_workspace)
    with sqlite3.connect(code_map_currentness.index_database(workspace)) as connection:
        connection.execute(
            "INSERT INTO files(path,digest,language,is_test,generated) VALUES(?,?,?,?,?)",
            (raw_path, "a" * 64, "python", 0, 0),
        )
        connection.commit()

    response = await _doctor_response(workspace, mode="audit")

    assert response.result_available is True
    assert response.index_state == "unchecked"
    assert response.result["changed_source_paths_status"] == "unavailable"


@pytest.mark.asyncio
async def test_stale_doctor_metadata_audit_projects_stat_failure_as_unavailable(
    public_workspace: LocalWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Doctor fails closed when a metadata candidate cannot be statted safely."""
    from contextunity.forge.workspace import code_map_doctor
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

    workspace = _prepare_public_query_workspace(public_workspace)
    (workspace.root / "services/demo/runtime.py").write_text(
        "def target() -> str:\n    return 'changed'\n", encoding="utf-8"
    )

    def unavailable_digest(*_args: object, **_kwargs: object) -> object:
        raise LocalEvidenceUnavailableError("digest unavailable")

    monkeypatch.setattr(code_map_doctor, "file_digest", unavailable_digest)
    response = await _doctor_response(workspace, mode="audit")

    assert response.result_available is True
    assert response.evidence_currentness == "unchecked_source"
    assert response.result["changed_source_paths_status"] == "unavailable"
    assert response.result["changed_source_paths_completeness"] == "unavailable"


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement", ["root", "ancestor", "file"])
async def test_stale_doctor_audit_rejects_route_replacement_after_final_version_check(
    public_workspace: LocalWorkspace,
    monkeypatch: pytest.MonkeyPatch,
    replacement: str,
) -> None:
    """Doctor audit fails closed when a descriptor route changes after version validation."""
    from contextunity.forge.workspace import source_descriptor

    workspace = _prepare_public_query_workspace(public_workspace)
    source = workspace.root / "services/demo/runtime.py"
    source.write_text("def target() -> str:\n    return 'changed'\n", encoding="utf-8")
    original_same_file_version = source_descriptor.same_file_version

    def replace_after_version_check(before: os.stat_result, after: os.stat_result) -> bool:
        if replacement == "root":
            workspace.root.rename(workspace.root.with_name("replaced-root"))
        elif replacement == "ancestor":
            source.parent.rename(source.parent.with_name("replaced-demo"))
        else:
            source.rename(source.with_name("replaced-runtime.py"))
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("def target() -> str:\n    return 'replacement'\n", encoding="utf-8")
        return original_same_file_version(before, after)

    monkeypatch.setattr(source_descriptor, "same_file_version", replace_after_version_check)

    response = await _doctor_response(workspace, mode="audit")

    assert response.result_available is True
    assert response.result["changed_source_paths_status"] == "unavailable"
    assert response.result["changed_source_paths_completeness"] == "unavailable"


def test_exact_source_comparison_rejects_workspace_identity_replacement(
    public_workspace: LocalWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The explicit exact-comparison primitive retains its workspace fence."""
    from contextunity.forge.workspace import snapshot_compare
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

    workspace = _prepare_public_query_workspace(public_workspace)
    identity_checks = 0

    def workspace_is_current(_workspace: LocalWorkspace) -> bool:
        nonlocal identity_checks
        identity_checks += 1
        return identity_checks == 1

    monkeypatch.setattr(snapshot_compare, "workspace_instance_is_current", workspace_is_current)

    with sqlite3.connect(workspace.cache_dir / "code-map.sqlite") as connection:
        persisted = snapshot_compare.read_persisted_source_files(connection)
    with pytest.raises(LocalEvidenceUnavailableError):
        snapshot_compare.compare_current_source_paths(workspace, persisted)

    assert identity_checks >= 2


def test_currentness_snapshot_imports_remain_stable_and_current(tmp_path: Path) -> None:
    """Currentness snapshot extraction keeps the existing import and freshness contract."""
    from contextunity.forge.workspace.code_map import index_inventory
    from contextunity.forge.workspace.code_map_currentness import (
        current,
        current_in_snapshot,
        index_database,
        is_current,
        source_revision,
    )

    workspace = prepare_current_query_workspace(tmp_path)
    database = index_database(workspace)
    revision_kind, revision = source_revision(workspace.root, database)
    result = current(
        database,
        revision if revision_kind == "corpus" else None,
        index_inventory.INDEX_VERSION,
        workspace.root.resolve(),
        revision if revision_kind == "worktree" else None,
    )
    with sqlite3.connect(database) as connection:
        snapshot, state = current_in_snapshot(
            connection,
            digest=revision if revision_kind == "corpus" else None,
            version=index_inventory.INDEX_VERSION,
            root=workspace.root.resolve(),
            git_fingerprint=revision if revision_kind == "worktree" else None,
        )

    assert result is not None
    assert snapshot is not None
    assert state == "current"
    assert is_current(workspace.root, database) is True
