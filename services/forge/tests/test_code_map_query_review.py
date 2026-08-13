"""Review regressions for Code Map public freshness and result bounds."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal

import pytest
from contextunity.core.types import JsonDict
from pydantic import ValidationError
from support.canonical_git import CanonicalGit

from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError


def _workspace(root: Path) -> SimpleNamespace:
    return SimpleNamespace(
        monorepo_path=lambda: root,
        workspace_path=lambda: root.parent,
        local_evidence_cache_root=str(root.parent / ".cache"),
    )


def _prepare_public_service(root: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    from contextunity.forge.workspace import service

    CanonicalGit.bind(root, monkeypatch)
    monkeypatch.setattr(service, "get_config", lambda: _workspace(root))
    monkeypatch.setattr(service, "_cache_root", lambda: root.parent / ".cache")
    return service


def _build(service: Any) -> Path:
    workspace = service._workspace()
    database = workspace.cache_dir / "code-map.sqlite"
    service.index_builder.build(workspace.root, database, force=True)
    return database


@pytest.mark.parametrize(
    ("refresh", "response_type"),
    [
        ("never", "ready"),
        ("force", "pending"),
        ("auto", "pending"),
        ("never", "stale"),
    ],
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

    def fake_query(*_args: object, **kwargs: object) -> object:
        captured.append(kwargs)
        return response

    monkeypatch.setattr(code_map_service, "_workspace", lambda: object())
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
    service = _prepare_public_service(root, monkeypatch)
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
    _build(service)

    result = service.code_map_query(
        operation="inspect", selector="function:target", limit=2, refresh="never"
    )

    assert result.status == "ready"
    assert len(result.result["related_nodes"]) <= 2
    assert result.result["truncated"] is True


@pytest.mark.parametrize(
    ("refresh", "expected_status"),
    [("never", "stale"), ("auto", "pending")],
)
def test_public_query_becomes_stale_when_source_changes_during_backend_query(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    refresh: str,
    expected_status: str,
) -> None:
    """Kill the mutation that checks freshness only before a non-inspect query."""
    from contextunity.forge.workspace import code_map_query as query_owner

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    _build(service)
    execute_query = query_owner.execute_query

    def mutate_after_query(*args: Any, **kwargs: Any) -> JsonDict:
        result = execute_query(*args, **kwargs)
        source.write_text("def target() -> int:\n    return 2\n", encoding="utf-8")
        return result

    monkeypatch.setattr(query_owner, "execute_query", mutate_after_query)
    result = service.code_map_query(operation="query", selector="target", refresh=refresh)

    assert result.status == expected_status
    assert result.index_state == "stale"
    assert result.result_available is True
    if refresh == "auto":
        assert result.job_id


def test_public_inspect_rejects_same_size_write_after_descriptor_capture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that compares pathname identity without timestamp fields."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    original = "def target() -> int:\n    return 1\n"
    replacement = "def target() -> int:\n    return 2\n"
    assert len(original) == len(replacement)
    source.write_text(original, encoding="utf-8")
    _build(service)
    real_open = Path.open

    class WriteAfterCapture:
        def __init__(self, handle: Any) -> None:
            self.handle = handle

        def __enter__(self) -> WriteAfterCapture:
            self.handle.__enter__()
            return self

        def __exit__(self, *args: Any) -> Any:
            result = self.handle.__exit__(*args)
            source.write_text(replacement, encoding="utf-8")
            return result

        def fileno(self) -> int:
            return self.handle.fileno()

        def read(self, size: int = -1) -> bytes:
            return self.handle.read(size)

    def racing_open(path: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        handle = real_open(path, mode, *args, **kwargs)
        return WriteAfterCapture(handle) if path == source and mode == "rb" else handle

    monkeypatch.setattr(Path, "open", racing_open)
    result = service.code_map_query(
        operation="inspect", selector="function:target", refresh="never"
    )

    assert result.status == "stale"
    assert result.result["source"] is None
    assert result.result["source_status"] == "source_changed"


def test_public_query_reports_freshness_capture_unavailable_without_enqueuing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that enqueues a refresh after a failed revision capture."""
    from contextunity.forge.workspace import code_map_query as query_owner

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)

    def freshness_unavailable(*_args: Any, **_kwargs: Any) -> bool:
        raise LocalEvidenceUnavailableError()

    def unexpected_enqueue(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("unversioned refresh must not enqueue")

    monkeypatch.setattr(
        query_owner.index_builder,
        "is_current",
        freshness_unavailable,
    )
    monkeypatch.setattr(
        service,
        "_enqueue_code_map_refresh_impl",
        unexpected_enqueue,
    )

    result = service.code_map_query(operation="query", selector="target", refresh="auto")

    assert result.status == "stale"
    assert result.index_state == "stale"
    assert result.result_available is False
    assert result.result["freshness_status"] == "unavailable"
    assert result.refresh_warning_code == "FORGE_LOCAL_EVIDENCE_UNAVAILABLE"
