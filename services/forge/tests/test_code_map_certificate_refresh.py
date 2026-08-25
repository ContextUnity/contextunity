"""Active-certificate source-drift refresh regressions."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

import pytest

from contextunity.forge.jobs.contracts import EnqueueResult
from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map_verification import VerifiedGeneration
from contextunity.forge.workspace.contracts import CodeMapPendingResult, CodeMapStaleResult
from contextunity.forge.workspace.identity import LocalWorkspace


def _workspace(root: Path) -> LocalWorkspace:
    return LocalWorkspace(root, root, root / ".cache", "certificate-refresh")


@pytest.mark.parametrize(
    ("refresh", "expected_status", "expected_force"),
    [
        ("never", "stale", None),
        ("auto", "pending", False),
        ("force", "pending", True),
    ],
)
def test_active_certificate_source_drift_refreshes_without_raw_query(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    refresh: Literal["auto", "force", "never"],
    expected_status: Literal["pending", "stale"],
    expected_force: bool | None,
) -> None:
    """A stale active certificate fails closed and queues only requested refresh work."""
    from contextunity.forge.workspace import code_map_query as query_runtime
    from contextunity.forge.workspace import code_map_verification

    source = tmp_path / "services/demo/runtime.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    workspace = _workspace(tmp_path)
    index_builder.build(tmp_path, workspace.cache_dir / "code-map.sqlite", force=True)
    certificate = asyncio.run(code_map_verification.verify(workspace))
    source.write_text("def changed() -> None:\n    pass\n", encoding="utf-8")
    refresh_calls: list[tuple[bool, bool]] = []

    def enqueue(
        workspace: LocalWorkspace,
        *,
        force: bool,
        bypass_debounce: bool = False,
    ) -> EnqueueResult:
        assert workspace is not None
        refresh_calls.append((force, bypass_debounce))
        return {
            "job_id": "job-certificate-drift",
            "state": "queued",
            "deduplicated": False,
            "sequence": 1,
            "revision": "revision-certificate-drift",
        }

    def active_certificate(workspace: LocalWorkspace) -> VerifiedGeneration:
        assert workspace is not None
        return certificate

    def raw_query(*args: object, **kwargs: object) -> object:
        pytest.fail("stale certificate must not execute raw query")

    monkeypatch.setattr(code_map_verification, "active_generation", active_certificate)
    monkeypatch.setattr(query_runtime, "execute_query", raw_query)

    response = query_runtime.query_code_map(
        workspace,
        operation="overview",
        selector=None,
        selector_to=None,
        depth=None,
        limit=10,
        direction=None,
        view=None,
        profile=None,
        with_rationale=None,
        refresh=refresh,
        enqueue_refresh=enqueue,
    )

    assert response.status == expected_status
    assert response.index_state == "stale"
    assert response.result_available is False
    assert response.result == {
        "status": "stale",
        "database_state": "stale",
        "refresh_required": True,
    }
    if expected_force is None:
        assert isinstance(response, CodeMapStaleResult)
        assert refresh_calls == []
        assert response.refresh_warning_code is None
    else:
        assert isinstance(response, CodeMapPendingResult)
        assert refresh_calls == [(expected_force, False)]
        assert "refresh_warning_code" not in response.model_dump()
        assert response.job_id == "job-certificate-drift"
        assert response.revision == "revision-certificate-drift"
        assert response.state == "queued"
