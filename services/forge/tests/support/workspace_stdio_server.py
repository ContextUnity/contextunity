"""Disposable production stdio server for Code Map publication tests."""

from __future__ import annotations

import os
import select
import sqlite3
import stat
import subprocess
import sys
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from functools import wraps
from pathlib import Path

from contextunity.forge.workspace.code_map.index_types import JsonObject


def _request_id() -> str:
    """Read the current FastMCP request through its supported context dependency."""
    from fastmcp.server.dependencies import get_context

    request_context = get_context().request_context
    if request_context is None or not isinstance(request_context.request_id, (int, str)):
        raise RuntimeError("stdio server did not expose a scalar MCP request identity")
    return str(request_context.request_id)


def _install_selector_barrier() -> None:
    """Hold the first selector resolution while same-workspace reads queue behind it."""
    ready_dir = os.environ.get("CU_TEST_SELECTOR_READY_DIR")
    if ready_dir is None:
        return
    first_ready_path = Path(os.environ["CU_TEST_SELECTOR_FIRST_READY_PATH"])
    release_path = Path(os.environ["CU_TEST_SELECTOR_RELEASE_PATH"])
    deadline = time.monotonic() + float(os.environ.get("CU_TEST_SELECTOR_TIMEOUT", "10"))
    from contextunity.forge.workspace.code_map import index_query_selectors

    original = index_query_selectors.resolve_one

    def barrier(
        connection: sqlite3.Connection, selector: str, *, candidate_limit: int = 16
    ) -> tuple[JsonObject, set[str]]:
        marker = Path(ready_dir) / f"{os.getpid()}-request-{_request_id()}"
        Path(ready_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            marker.touch(exist_ok=False)
        except FileExistsError:
            return original(connection, selector, candidate_limit=candidate_limit)
        else:
            if len(list(Path(ready_dir).iterdir())) == 1:
                first_ready_path.write_text("first-selector-entered", encoding="utf-8")
                while not release_path.exists():
                    if time.monotonic() >= deadline:
                        raise TimeoutError("selector barrier did not receive the release signal")
                    time.sleep(0.01)
            elif not release_path.exists():
                raise RuntimeError("same-workspace selector resolution overlapped before release")
        return original(connection, selector, candidate_limit=candidate_limit)

    index_query_selectors.resolve_one = barrier


def _install_query_timeout() -> None:
    """Force one real SQLite explain traversal to exceed the public request budget."""
    timeout = os.environ.get("CU_TEST_CODE_MAP_TIMEOUT_SECONDS")
    if timeout is None:
        return
    from contextunity.forge.workspace import code_map_request
    from contextunity.forge.workspace.code_map import index_query_impact

    setattr(code_map_request, "_QUERY_DEADLINE_SECONDS", float(timeout))
    original = index_query_impact.explain

    def slow_explain(
        connection: sqlite3.Connection,
        selector: str,
        *,
        depth: int = 2,
        limit: int = 80,
        profile: str = "runtime",
    ) -> JsonObject:
        connection.execute(
            "WITH RECURSIVE spin(value) AS (SELECT 1 UNION ALL "
            "SELECT value + 1 FROM spin WHERE value < 100000000) "
            "SELECT sum(value) FROM spin"
        ).fetchone()
        return original(connection, selector, depth=depth, limit=limit, profile=profile)

    index_query_impact.explain = slow_explain


def _install_ast_grep_fault() -> None:
    """Replace only the external ast-grep process for stdio fault projection."""
    fault = os.environ.get("CU_TEST_AST_GREP_FAULT")
    if fault is None:
        return
    from contextunity.forge.workspace import ast_search
    from contextunity.forge.workspace.exceptions import (
        LocalEvidenceInvalidArgumentError,
        LocalEvidenceUnavailableError,
    )

    def fake_ast_grep(
        _command: list[str],
        *,
        cwd: Path,
        timeout_seconds: int,
        check: Callable[[], None] | None = None,
        stdout_line_limit: int | None = None,
        pass_fds: tuple[int, ...] = (),
    ) -> tuple[bytes, bytes]:
        del cwd, timeout_seconds, stdout_line_limit
        if len(pass_fds) != 1 or not stat.S_ISDIR(os.fstat(pass_fds[0]).st_mode):
            raise RuntimeError("test ast-grep did not receive the snapshot directory descriptor")
        if check is not None:
            check()
        if fault == "invalid-argument":
            try:
                raise RuntimeError("invalid-pattern-secret")
            except RuntimeError as error:
                raise LocalEvidenceInvalidArgumentError(
                    "ast-grep rejected the structural pattern"
                ) from error
        if fault == "malformed-output":
            return b"{malformed-output-secret}\n", b""
        if fault == "unavailable":
            try:
                raise FileNotFoundError("missing-executable-secret")
            except FileNotFoundError as error:
                raise LocalEvidenceUnavailableError(
                    "ast-grep is unavailable for local evidence search"
                ) from error
        raise RuntimeError(f"unsupported AST fault fixture: {fault}")

    setattr(ast_search, "_run_ast_grep", fake_ast_grep)


def _install_docs_brain_fake() -> None:
    """Supply only the external Brain boundary for the fresh local-MCP reset test."""
    if os.environ.get("CU_TEST_FAKE_DOCS_BRAIN") != "1":
        return
    from contextunity.forge.lab.mcp.tools import docs

    class FakeBrain:
        async def close(self) -> None:
            return None

        async def query_cells(self, **_kwargs: object) -> list[dict[str, object]]:
            return [
                {
                    "cell_kind": "documentation",
                    "source_type": "documentation",
                    "content": "test documentation",
                    "metadata": {
                        "kind": "documentation",
                        "source_family": "documentation",
                        "normalization_profile_id": "documentation-symbols",
                        "source_path": "docs/fake.md",
                        "source_record_key": "markdown:0",
                        "source_revision_id": "test-revision",
                        "symbol": "Fake document",
                        "source_record_ordinal": 0,
                        "doc_type": "markdown",
                        "source_key": "docs/fake.md",
                    },
                }
            ]

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[FakeBrain, None]:
        yield FakeBrain()

    docs.open_brain_for_docs_read = open_brain


def _install_long_poll_cancellation_barrier() -> None:
    """Expose a public long-poll request identifier before it awaits job events."""
    ready_path = os.environ.get("CU_TEST_LONG_POLL_CANCEL_READY_PATH")
    if ready_path is None:
        return
    from contextunity.forge.workspace import service
    from contextunity.forge.workspace.contracts import WorkspaceJobEvents

    original = service.read_workspace_job_events

    @wraps(original)
    async def blocked(
        subscription_id: str,
        limit: int = 20,
        wait_ms: int = 0,
    ) -> WorkspaceJobEvents:
        Path(ready_path).write_text(_request_id(), encoding="utf-8")
        return await original(subscription_id, limit, wait_ms)

    service.read_workspace_job_events = blocked


def _install_heavy_workspace_cancellation_barrier() -> None:
    """Block one real heavy tool until its request owner observes protocol cancellation."""
    tool_name = os.environ.get("CU_TEST_HEAVY_CANCEL_TOOL")
    if tool_name is None:
        return
    ready_path = Path(os.environ["CU_TEST_HEAVY_CANCEL_READY_PATH"])
    interrupted_path = Path(os.environ["CU_TEST_HEAVY_CANCEL_INTERRUPTED_PATH"])
    release_path = Path(os.environ["CU_TEST_HEAVY_CANCEL_RELEASE_PATH"])
    completed_path = Path(os.environ["CU_TEST_HEAVY_CANCEL_COMPLETED_PATH"])
    from contextunity.forge.workspace import service
    from contextunity.forge.workspace.code_map_query import (
        register_workspace_subprocess,
        unregister_workspace_subprocess,
        workspace_request_cancelled,
    )

    if tool_name == "ast_grep_search":
        from contextunity.forge.workspace import ast_search

        def blocked_ast_grep(
            _command: list[str],
            *,
            cwd: Path,
            timeout_seconds: int,
            check: Callable[[], None] | None = None,
            stdout_line_limit: int | None = None,
            pass_fds: tuple[int, ...] = (),
        ) -> tuple[bytes, bytes]:
            assert check is not None
            check()
            del timeout_seconds, stdout_line_limit
            if len(pass_fds) != 1 or not stat.S_ISDIR(os.fstat(pass_fds[0]).st_mode):
                raise RuntimeError(
                    "test ast-grep did not receive the snapshot directory descriptor"
                )
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    "import sys; sys.stdout.write('ready\\n'); sys.stdout.flush(); "
                    "sys.stdin.buffer.read(1)",
                ],
                cwd=str(cwd),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                pass_fds=pass_fds,
            )
            register_workspace_subprocess(process)
            try:
                assert process.stdout is not None
                readable, _, _ = select.select([process.stdout], [], [], 5)
                if not readable or process.stdout.readline() != "ready\n":
                    raise TimeoutError("test ast-grep child did not acknowledge its control pipe")
                ready_path.write_text(_request_id(), encoding="utf-8")
                deadline = time.monotonic() + 5
                while not workspace_request_cancelled():
                    if time.monotonic() >= deadline:
                        raise TimeoutError("test did not cancel ast-grep workspace request")
                    time.sleep(0.01)
                process.terminate()
                process.wait(timeout=5)
                interrupted_path.write_text("interrupted", encoding="utf-8")
                deadline = time.monotonic() + 5
                while not release_path.exists():
                    if time.monotonic() >= deadline:
                        raise TimeoutError("test did not release cancelled ast-grep worker")
                    time.sleep(0.01)
                completed_path.write_text("completed", encoding="utf-8")
                return b"", b""
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
                unregister_workspace_subprocess(process)

        setattr(ast_search, "_run_ast_grep", blocked_ast_grep)
        return

    if tool_name == "worktree":
        from contextunity.forge.workspace import snapshot_diff
        from contextunity.forge.workspace.contracts import WorktreeDiffResponse
        from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError
        from contextunity.forge.workspace.snapshot_reader import Snapshot

        original_compare_snapshot_contents = snapshot_diff.compare_snapshot_contents
        request_blocked = False

        @wraps(original_compare_snapshot_contents)
        def blocked_compare_snapshot_contents(
            base: Snapshot,
            other: Snapshot,
            *,
            limit: int,
            check: Callable[[], None] | None = None,
        ) -> WorktreeDiffResponse:
            nonlocal request_blocked
            if request_blocked:
                return original_compare_snapshot_contents(base, other, limit=limit, check=check)
            request_blocked = True
            ready_path.write_text(_request_id(), encoding="utf-8")
            deadline = time.monotonic() + 5
            while True:
                try:
                    if check is not None:
                        check()
                except LocalEvidenceQueryTimeoutError:
                    break
                if workspace_request_cancelled():
                    break
                if time.monotonic() >= deadline:
                    raise TimeoutError("test did not cancel persisted worktree diff request")
                time.sleep(0.01)
            interrupted_path.write_text("interrupted", encoding="utf-8")
            while not release_path.exists():
                if time.monotonic() >= deadline:
                    raise TimeoutError("test did not release cancelled persisted worktree diff")
                time.sleep(0.01)
            completed_path.write_text("completed", encoding="utf-8")
            return original_compare_snapshot_contents(base, other, limit=limit, check=check)

        snapshot_diff.compare_snapshot_contents = blocked_compare_snapshot_contents
        return

    if tool_name == "code_map_prove_removal":
        from contextunity.forge.workspace import removal_proof

        original_worktree_fingerprint = removal_proof.worktree_fingerprint

        def blocked_worktree_fingerprint(root: Path) -> str | None:
            ready_path.write_text(_request_id(), encoding="utf-8")
            deadline = time.monotonic() + 5
            while not workspace_request_cancelled():
                if time.monotonic() >= deadline:
                    raise TimeoutError("test did not cancel removal-proof workspace request")
                time.sleep(0.01)
            interrupted_path.write_text("interrupted", encoding="utf-8")
            deadline = time.monotonic() + 5
            while not release_path.exists():
                if time.monotonic() >= deadline:
                    raise TimeoutError("test did not release cancelled removal-proof worker")
                time.sleep(0.01)
            completed_path.write_text("completed", encoding="utf-8")
            return original_worktree_fingerprint(root)

        removal_proof.worktree_fingerprint = blocked_worktree_fingerprint
        return

    original = getattr(service, tool_name)

    @wraps(original)
    def blocked(*args: object, **kwargs: object) -> None:
        del args, kwargs
        ready_path.write_text(_request_id(), encoding="utf-8")
        deadline = time.monotonic() + 5
        while not workspace_request_cancelled():
            if time.monotonic() >= deadline:
                raise TimeoutError("test did not cancel heavy workspace request")
            time.sleep(0.01)
        interrupted_path.write_text("interrupted", encoding="utf-8")
        while not release_path.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("test did not release cancelled heavy workspace worker")
            time.sleep(0.01)
        completed_path.write_text("completed", encoding="utf-8")

    setattr(service, tool_name, blocked)


def _configure() -> None:
    from contextunity.forge.config import get_config
    from contextunity.forge.workspace.runtime import workspace_for_config

    expected_database = os.environ["CU_TEST_CODE_MAP_DATABASE"]
    workspace = workspace_for_config(get_config())
    actual_database = workspace.cache_dir / "code-map.sqlite"
    if str(actual_database) != expected_database or not actual_database.is_file():
        raise RuntimeError(f"test Code Map cache mismatch: {actual_database}")


if __name__ == "__main__":
    _configure()
    _install_selector_barrier()
    _install_query_timeout()
    _install_ast_grep_fault()
    _install_docs_brain_fake()
    _install_long_poll_cancellation_barrier()
    _install_heavy_workspace_cancellation_barrier()
    from contextunity.forge.mcp.server import create_local_mcp

    create_local_mcp().run("stdio", show_banner=False)
