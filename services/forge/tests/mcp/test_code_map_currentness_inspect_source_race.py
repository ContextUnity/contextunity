"""Code Map inspect-source race public-seam tests."""

from __future__ import annotations

from pathlib import Path
from typing import BinaryIO, Literal, Self

import pytest
from support.workspace_mcp_fixtures import build_code_map_for_test, workspace_config

from contextunity.forge.workspace.contracts import CodeMapPendingResult, CodeMapStaleResult
from contextunity.forge.workspace.identity import LocalWorkspace

pytest_plugins = ("support.workspace_mcp_fixtures",)

RefreshPolicy = Literal["auto", "never"]


@pytest.mark.parametrize("refresh", ("never", "auto"))
def test_inspect_digest_race_updates_outer_freshness_and_refresh_receipt(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    refresh: RefreshPolicy,
) -> None:
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages/core/example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    build_code_map_for_test(tools)
    real_current = code_map_currentness.index_current

    def mutate_after_freshness_check(local_workspace: LocalWorkspace, database: Path) -> bool:
        current = real_current(local_workspace, database)
        assert current is True
        source.write_text("def example() -> str:\n    return 'new'\n", encoding="utf-8")
        return current

    if refresh == "never":
        source.write_text("def example() -> str:\n    return 'new'\n", encoding="utf-8")
    else:
        monkeypatch.setattr(code_map_currentness, "index_current", mutate_after_freshness_check)
    result = tools.code_map_query(
        operation="inspect",
        selector="function:example",
        refresh=refresh,
    )

    assert result.index_state == "stale"
    assert result.result_available is True
    assert result.result["source"] is None
    assert result.result["source_status"] == "digest_mismatch"
    if refresh == "auto":
        assert isinstance(result, CodeMapPendingResult)
        assert result.job_id
    else:
        assert isinstance(result, CodeMapStaleResult)


@pytest.mark.parametrize("refresh", ("never", "auto"))
def test_inspect_source_capture_race_preserves_safe_result_without_unverified_bytes(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    refresh: RefreshPolicy,
) -> None:
    import builtins

    from contextunity.forge.workspace import service as tools

    source = workspace / "packages/core/example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    build_code_map_for_test(tools)
    real_open = Path.open

    class MutatingReader:
        def __init__(self, handle: BinaryIO) -> None:
            self.handle = handle

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_args: object) -> None:
            self.handle.close()

        def fileno(self) -> int:
            return self.handle.fileno()

        def read(self, size: int = -1) -> bytes:
            data = self.handle.read(size)
            with builtins.open(source, "w", encoding="utf-8") as replacement:
                replacement.write("def example() -> str:\n    return 'new'\n")
            return data

    def racing_open(
        path: Path,
        mode: str = "r",
        *,
        buffering: int = -1,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ) -> object:
        if path == source and mode == "rb":
            return MutatingReader(real_open(path, "rb"))
        return real_open(
            path,
            mode,
            buffering=buffering,
            encoding=encoding,
            errors=errors,
            newline=newline,
        )

    monkeypatch.setattr(Path, "open", racing_open)
    result = tools.code_map_query(
        operation="inspect",
        selector="function:example",
        refresh=refresh,
    )

    assert result.index_state == "stale"
    assert result.result["source"] is None
    assert result.result["source_status"] == "source_changed"
    if refresh == "auto":
        assert isinstance(result, CodeMapPendingResult)
        assert result.job_id
    else:
        assert isinstance(result, CodeMapStaleResult)
