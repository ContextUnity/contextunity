"""Code Map review regressions by bounded behavioral seam."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from types import TracebackType
from typing import BinaryIO, Literal, TextIO, overload

import pytest
from contextunity.core.types import JsonDict
from pydantic import ValidationError
from support.code_map_review import CodeMapQueryExecutor, build_code_map, prepare_public_service

from contextunity.forge.workspace import code_map_query as code_map_query_owner
from contextunity.forge.workspace import code_map_service
from contextunity.forge.workspace.code_map_operations import CodeMapProfile, DoctorMode
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.worktree_contracts import LocalWorkspace


def test_public_query_rejects_correlated_snapshot_deletion_before_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stale corpus hash cannot admit a coherent-but-deleted Code Map projection."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = build_code_map(service)
    with sqlite3.connect(database) as connection:
        original_corpus_hash = connection.execute(
            "SELECT value FROM metadata WHERE key='corpus_hash'"
        ).fetchone()
        selected = connection.execute("SELECT path FROM files ORDER BY path LIMIT 1").fetchone()
        assert selected is not None
        path = str(selected[0])
        connection.execute("DELETE FROM edges")
        connection.execute("DELETE FROM nodes")
        connection.execute("DELETE FROM errors")
        connection.execute("DELETE FROM resolution_coverage")
        connection.execute("DELETE FROM file_extractions WHERE path=?", (path,))
        connection.execute("DELETE FROM files WHERE path=?", (path,))
        connection.commit()
        assert connection.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert (
            connection.execute("SELECT value FROM metadata WHERE key='corpus_hash'").fetchone()
            == original_corpus_hash
        )

    assert code_map_query_owner.index_builder.is_current(root, database) is False
    result = service.code_map_query(operation="query", selector="target", refresh="never")

    assert result.status == "stale"
    assert result.index_state == "invalid"
    assert result.result_available is False
    assert result.result == {
        "status": "stale",
        "database_state": "invalid",
        "refresh_required": True,
    }


@pytest.mark.parametrize(
    ("metadata_key", "incompatible_value", "expected_index_state"),
    (("schema_version", "incompatible", "invalid"), ("index_version", "incompatible", "stale")),
)
def test_public_doctor_keeps_incompatible_snapshot_versions_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    metadata_key: Literal["schema_version", "index_version"],
    incompatible_value: str,
    expected_index_state: Literal["invalid", "stale"],
) -> None:
    """Version incompatibility must not be promoted to an unchecked Doctor result."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = build_code_map(service)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE metadata SET value=? WHERE key=?", (incompatible_value, metadata_key)
        )
        connection.commit()

    result = service.code_map_query(operation="doctor", refresh="never")

    assert result.status == "stale"
    assert result.index_state == expected_index_state
    assert result.result_available is False
    assert result.result["database_state"] == expected_index_state


@pytest.mark.parametrize(
    ("refresh", "response_type"),
    [("never", "ready"), ("force", "pending"), ("auto", "pending"), ("never", "stale")],
)
def test_public_discover_validates_available_stale_and_pending_results(
    monkeypatch: pytest.MonkeyPatch,
    refresh: Literal["auto", "force", "never"],
    response_type: str,
) -> None:
    """Reject malformed discovery data before any public response can serialize it."""
    from contextunity.forge.workspace import code_map_service, contracts

    malformed_result: JsonDict = {
        "candidates": [{}],
        "total": 1,
        "page_state": "results",
        "next_cursor": "x" * 2049,
        "truncated": False,
        "index_fingerprint": "f" * 64,
        "corpus_status": "incomplete",
        "incomplete_reasons": ["unexpected"],
    }
    if response_type == "ready":
        response = contracts.CodeMapQueryResult(
            workspace_id="workspace-red",
            index_fingerprint="f" * 64,
            refreshed=False,
            operation="discover",
            result=malformed_result,
        )
    elif response_type == "pending":
        response = contracts.CodeMapPendingResult(
            workspace_id="workspace-red",
            index_state="stale",
            index_fingerprint="f" * 64,
            result_available=True,
            operation="discover",
            result=malformed_result,
            job_id="job-red",
            revision="revision-red",
            state="queued",
        )
    else:
        response = contracts.CodeMapStaleResult(
            workspace_id="workspace-red",
            index_state="stale",
            index_fingerprint="f" * 64,
            result_available=True,
            operation="discover",
            result=malformed_result,
        )
    captured: list[dict[str, object]] = []

    def fake_query(*_args: object, **kwargs: object) -> contracts.CodeMapQueryResponse:
        captured.append(kwargs)
        return response

    workspace = LocalWorkspace(
        root=Path("/workspace-red"),
        workspace_root=Path("/workspace-red"),
        cache_dir=Path("/workspace-red/.cache"),
        workspace_id="workspace-red",
    )
    monkeypatch.setattr(code_map_service, "_workspace", lambda: workspace)
    monkeypatch.setattr(code_map_service, "query_code_map", fake_query)

    with pytest.raises(ValidationError):
        code_map_service.code_map_query(
            operation="discover",
            query_text="closed response",
            refresh=refresh,
        )

    assert captured[0]["refresh"] == refresh


def test_public_inspect_caps_related_node_union(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that independently caps incoming and outgoing relationships."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        """
def one() -> None: pass
def two() -> None: pass
def target() -> None:
    one()
    two()
def three() -> None: target()
def four() -> None: target()
""",
        encoding="utf-8",
    )
    build_code_map(service)

    result = service.code_map_query(
        operation="inspect", selector="function:target", limit=2, refresh="never"
    )

    assert result.status == "stale"
    assert result.result_available is True
    assert result.evidence_currentness == "unchecked_source"
    related_nodes = result.result["related_nodes"]
    assert isinstance(related_nodes, list)
    assert len(related_nodes) <= 2
    assert result.result["truncated"] is True


def test_public_inspect_allows_extended_source_context_without_expanding_traversal_depth(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Allow bounded inspect source context without relaxing traversal depth validation."""
    from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError

    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    build_code_map(service)

    inspected = service.code_map_inspect(
        "function:target",
        context_lines=30,
        refresh="never",
    )

    assert inspected.status == "stale"
    assert inspected.result_available is True
    assert inspected.evidence_currentness == "unchecked_source"
    symbol = inspected.result["symbol"]
    assert isinstance(symbol, dict)
    assert symbol["name"] == "target"
    invalid_queries: tuple[
        tuple[
            Literal["impact", "path", "neighbors"],
            str,
            str | None,
        ],
        ...,
    ] = (
        ("impact", "function:target", None),
        ("path", "function:target", "function:target"),
        ("neighbors", "function:target", None),
    )
    for operation, selector, selector_to in invalid_queries:
        with pytest.raises(
            LocalEvidenceInvalidArgumentError,
            match="depth must be between 1 and 8",
        ):
            service.code_map_query(
                operation=operation,
                selector=selector,
                selector_to=selector_to,
                depth=9,
                refresh="never",
            )


@pytest.mark.parametrize(
    ("refresh", "expected_status", "expected_available"),
    [("never", "stale", True), ("auto", "pending", False)],
)
def test_public_query_becomes_stale_when_source_changes_during_backend_query(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    refresh: Literal["auto", "never"],
    expected_status: Literal["pending", "stale"],
    expected_available: bool,
) -> None:
    """Kill the mutation that checks freshness only before a non-inspect query."""
    from contextunity.forge.workspace import code_map_query as query_owner

    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    build_code_map(service)
    execute_query: CodeMapQueryExecutor = query_owner.execute_query

    def mutate_after_query(
        connection: sqlite3.Connection,
        workspace: LocalWorkspace,
        *,
        operation: str,
        selector: str | None,
        selector_to: str | None,
        depth: int,
        limit: int,
        direction: Literal["both", "in", "out"],
        view: Literal["full", "paths-only", "summary"],
        profile: CodeMapProfile,
        with_rationale: bool,
        query_text: str | None = None,
        match_mode: str = "all",
        component: str | None = None,
        path_prefix: str | None = None,
        source_class: str | None = None,
        cursor: str | None = None,
        analysis_sql: str | None = None,
        mode: DoctorMode = "summary",
        progress_handler: Callable[[], int] | None = None,
        progress_opcodes: int = 1_000,
        deadline_exceeded: Callable[[], bool] | None = None,
    ) -> JsonDict:
        result = execute_query(
            connection,
            workspace,
            operation=operation,
            selector=selector,
            selector_to=selector_to,
            depth=depth,
            limit=limit,
            direction=direction,
            view=view,
            profile=profile,
            with_rationale=with_rationale,
            query_text=query_text,
            match_mode=match_mode,
            component=component,
            path_prefix=path_prefix,
            source_class=source_class,
            cursor=cursor,
            analysis_sql=analysis_sql,
            mode=mode,
            progress_handler=progress_handler,
            progress_opcodes=progress_opcodes,
            deadline_exceeded=deadline_exceeded,
        )
        source.write_text("def target() -> int:\n    return 2\n", encoding="utf-8")
        return result

    monkeypatch.setattr(query_owner, "execute_query", mutate_after_query)
    result = service.code_map_query(operation="query", selector="target", refresh=refresh)

    assert result.status == expected_status
    assert result.index_state == "stale"
    assert result.result_available is expected_available
    if result.status == "pending":
        assert result.result["database_state"] == "source_changed"
        assert result.job_id
    else:
        assert result.evidence_currentness == "unchecked_source"


def test_public_inspect_rejects_same_size_write_after_descriptor_capture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that compares pathname identity without timestamp fields."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    original = "def target() -> int:\n    return 1\n"
    replacement = "def target() -> int:\n    return 2\n"
    assert len(original) == len(replacement)
    source.write_text(original, encoding="utf-8")
    build_code_map(service)
    real_open = Path.open

    class WriteAfterCapture:
        def __init__(self, handle: BinaryIO, after_exit: Callable[[], None]) -> None:
            self.handle = handle
            self.after_exit = after_exit

        def __enter__(self) -> WriteAfterCapture:
            self.handle.__enter__()
            return self

        def __exit__(
            self,
            exception_type: type[BaseException] | None,
            exception: BaseException | None,
            traceback: TracebackType | None,
        ) -> bool | None:
            result = self.handle.__exit__(exception_type, exception, traceback)
            self.after_exit()
            return result

        def fileno(self) -> int:
            return self.handle.fileno()

        def read(self, size: int = -1) -> bytes:
            return self.handle.read(size)

    def replace_source() -> None:
        source.write_text(replacement, encoding="utf-8")

    @overload
    def racing_open(
        path: Path,
        mode: Literal["rb"] = "rb",
        buffering: int = -1,
        encoding: None = None,
        errors: None = None,
        newline: None = None,
    ) -> WriteAfterCapture: ...

    @overload
    def racing_open(
        path: Path,
        mode: Literal["w"],
        buffering: int = -1,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ) -> TextIO: ...

    def racing_open(
        path: Path,
        mode: Literal["rb", "w"] = "rb",
        buffering: int = -1,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ) -> WriteAfterCapture | TextIO:
        if mode == "rb":
            assert path == source
            handle = real_open(path, mode, buffering)
            return WriteAfterCapture(handle, replace_source)
        return real_open(path, mode, buffering, encoding, errors, newline)

    monkeypatch.setattr(Path, "open", racing_open)
    result = service.code_map_query(
        operation="inspect", selector="function:target", refresh="never"
    )

    assert result.status == "stale"
    assert result.result_available is False
    assert result.result["source"] is None
    assert result.result["source_status"] == "source_changed"
    assert result.result["refresh_required"] is True


@pytest.mark.parametrize("error_type", (OSError, LocalEvidenceUnavailableError))
def test_public_query_reports_initial_freshness_capture_unavailable_without_enqueuing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
) -> None:
    """Kill the mutation that enqueues a refresh after a failed revision capture."""
    from contextunity.forge.workspace import code_map_currentness

    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    build_code_map(service)

    def freshness_unavailable(*_args: object, **_kwargs: object) -> tuple[str, str]:
        raise error_type()

    def unexpected_enqueue(*_args: object, **_kwargs: object) -> object:
        pytest.fail("unversioned refresh must not enqueue")

    monkeypatch.setattr(
        code_map_currentness,
        "source_revision",
        freshness_unavailable,
    )
    monkeypatch.setattr(
        code_map_service,
        "_enqueue_code_map_refresh",
        unexpected_enqueue,
    )

    result = service.code_map_query(operation="query", selector="target", refresh="auto")

    assert result.status == "stale"
    assert result.index_state == "stale"
    assert result.result_available is False
    assert result.result["freshness_status"] == "unavailable"
    assert result.refresh_warning_code == "FORGE_LOCAL_EVIDENCE_UNAVAILABLE"


@pytest.mark.parametrize("error_type", (OSError, LocalEvidenceUnavailableError))
def test_public_query_reports_post_query_freshness_capture_unavailable_without_enqueuing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
) -> None:
    """The final source revision cannot leak a graph result or enqueue unversioned work."""
    from contextunity.forge.workspace import code_map_currentness

    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    build_code_map(service)
    revision = code_map_currentness.source_revision
    captures = 0

    def fail_second_capture(
        source_root: Path,
        database: Path,
        *,
        check: Callable[[], None] | None = None,
    ) -> tuple[str, str]:
        nonlocal captures
        captures += 1
        if captures == 2:
            raise error_type()
        return revision(source_root, database, check=check)

    def unexpected_enqueue(*_args: object, **_kwargs: object) -> object:
        pytest.fail("unversioned refresh must not enqueue")

    monkeypatch.setattr(code_map_currentness, "source_revision", fail_second_capture)
    monkeypatch.setattr(code_map_service, "_enqueue_code_map_refresh", unexpected_enqueue)

    result = service.code_map_query(operation="query", selector="target", refresh="auto")

    assert captures == 2
    assert result.status == "stale"
    assert result.index_state == "stale"
    assert result.result_available is False
    assert result.result == {
        "status": "stale",
        "database_state": "stale",
        "freshness_status": "unavailable",
        "refresh_required": True,
    }
    assert result.refresh_warning_code == "FORGE_LOCAL_EVIDENCE_UNAVAILABLE"
