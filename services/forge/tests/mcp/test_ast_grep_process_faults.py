"""Fault contracts for public AST search subprocess execution."""

from __future__ import annotations

import subprocess
import sys
import threading
from io import BytesIO
from pathlib import Path
from typing import Literal, Never, Protocol

import pytest

from contextunity.forge.workspace import ast_process
from contextunity.forge.workspace.contracts import AstGrepResult
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceInvariantError,
    LocalEvidenceUnavailableError,
)
from contextunity.forge.workspace.service import ast_grep_search
from contextunity.forge.workspace.source_snapshot import source_snapshot

pytest_plugins = ("support.workspace_mcp_fixtures",)

_OVERSIZED_OUTPUT_BYTES = 512 * 1024 + 1


class _AstGrepStream(Protocol):
    """The only pipe operations consumed by the process owner."""

    def read(self, size: int | None = -1, /) -> bytes: ...

    def close(self) -> None: ...


class _AstGrepProcess(Protocol):
    """Exact subprocess surface consumed by the AST search boundary."""

    @property
    def stdout(self) -> _AstGrepStream: ...

    @property
    def stderr(self) -> _AstGrepStream: ...

    def wait(self, timeout: float | None = None) -> int: ...

    def kill(self) -> None: ...


class _AstGrepPopen(Protocol):
    """Exact fixed-argument Popen call emitted by the AST search boundary."""

    def __call__(
        self,
        command: list[str],
        *,
        cwd: str,
        env: dict[str, str],
        stdout: int,
        stderr: int,
        pass_fds: tuple[int, ...],
    ) -> _AstGrepProcess: ...


class _FakeAstGrepProcess(_AstGrepProcess):
    def __init__(
        self,
        *,
        output: bytes = b"",
        error: bytes = b"",
        timeout: bool = False,
        return_code: int = 0,
    ) -> None:
        self._stdout = BytesIO(output)
        self._stderr = BytesIO(error)
        self._timeout = timeout
        self._return_code = return_code
        self.killed = False

    @property
    def stdout(self) -> BytesIO:
        return self._stdout

    @property
    def stderr(self) -> BytesIO:
        return self._stderr

    def wait(self, timeout: float | None = None) -> int:
        if self._timeout and not self.killed:
            if timeout is None:
                raise AssertionError("AST search must wait with a bounded timeout")
            raise subprocess.TimeoutExpired("ast-grep", timeout)
        return -9 if self.killed else self._return_code

    def kill(self) -> None:
        self.killed = True


class _FakeAstGrepPopen:
    def __init__(self, process: _FakeAstGrepProcess) -> None:
        self.process = process
        self.calls = 0

    def __call__(
        self,
        command: list[str],
        *,
        cwd: str,
        env: dict[str, str],
        stdout: int,
        stderr: int,
        pass_fds: tuple[int, ...],
    ) -> _FakeAstGrepProcess:
        assert command[:2] == ["ast-grep", "run"]
        assert cwd
        assert env["LC_ALL"] == "C"
        assert stdout == subprocess.PIPE
        assert stderr == subprocess.PIPE
        assert all(descriptor >= 0 for descriptor in pass_fds)
        self.calls += 1
        return self.process


class _StuckAstGrepReader(threading.Thread):
    def start(self) -> None:
        return None

    def join(self, timeout: float | None = None) -> None:
        del timeout

    def is_alive(self) -> bool:
        return True


def _install_popen(
    monkeypatch: pytest.MonkeyPatch,
    process: _FakeAstGrepProcess,
) -> _FakeAstGrepPopen:
    factory = _FakeAstGrepPopen(process)
    typed_factory: _AstGrepPopen = factory
    monkeypatch.setattr(ast_process.subprocess, "Popen", typed_factory)
    return factory


def _search_public_contract(workspace: Path) -> AstGrepResult:
    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("def sample() -> None:\n    return None\n", encoding="utf-8")
    return ast_grep_search(
        pattern="def $NAME($$$) -> $TYPE: $$$",
        language="python",
        paths=["services/demo"],
    )


def test_ast_grep_rejects_unclosed_reader_without_partial_output(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_popen(monkeypatch, _FakeAstGrepProcess())
    monkeypatch.setattr(ast_process.threading, "Thread", _StuckAstGrepReader)

    with pytest.raises(LocalEvidenceInvariantError, match="output stream did not close"):
        _search_public_contract(workspace)


def test_ast_grep_timeout_kills_the_fixed_subprocess(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = _FakeAstGrepProcess(timeout=True)
    _install_popen(monkeypatch, process)

    monotonic_values: list[float] = [0.0, 10.0, 10.0]

    def timeout_monotonic() -> float:
        return monotonic_values.pop(0)

    monkeypatch.setattr(ast_process.time, "monotonic", timeout_monotonic)
    started_at = ast_process.time.perf_counter()

    with pytest.raises(LocalEvidenceUnavailableError, match="timed out after 10s"):
        _search_public_contract(workspace)

    assert process.killed is True
    assert ast_process.time.perf_counter() - started_at < 1


@pytest.mark.parametrize("stream", ["output", "error"])
def test_ast_grep_oversized_output_rejects_without_partial_success(
    stream: Literal["output", "error"],
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = (
        _FakeAstGrepProcess(output=b"x" * _OVERSIZED_OUTPUT_BYTES)
        if stream == "output"
        else _FakeAstGrepProcess(error=b"x" * _OVERSIZED_OUTPUT_BYTES)
    )
    _install_popen(monkeypatch, process)

    with pytest.raises(LocalEvidenceInvariantError, match="output exceeded"):
        _search_public_contract(workspace)

    assert process.killed is False


@pytest.mark.parametrize(
    ("return_code", "error", "exception"),
    [
        (7, b"internal path /secret/token", LocalEvidenceUnavailableError),
        (2, b"PatternError: invalid pattern near /secret/token", LocalEvidenceInvalidArgumentError),
    ],
)
def test_ast_grep_nonzero_exit_is_typed_and_redacted(
    return_code: int,
    error: bytes,
    exception: type[Exception],
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_popen(
        monkeypatch,
        _FakeAstGrepProcess(error=error, return_code=return_code),
    )

    with pytest.raises(exception) as captured:
        _search_public_contract(workspace)

    assert "secret" not in str(captured.value)


def test_ast_grep_no_match_exit_is_an_empty_public_success(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_popen(monkeypatch, _FakeAstGrepProcess(return_code=1))

    result = _search_public_contract(workspace)

    assert result.match_count == 0
    assert result.matches == []


def test_ast_grep_spawn_os_error_is_redacted_and_typed(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every OS spawn failure is unavailable evidence without host detail leakage."""

    def reject_spawn(
        command: list[str],
        *,
        cwd: str,
        env: dict[str, str],
        stdout: int,
        stderr: int,
        pass_fds: tuple[int, ...],
    ) -> Never:
        del command, cwd, env, stdout, stderr, pass_fds
        raise PermissionError("/private/host/ast-grep")

    monkeypatch.setattr(ast_process.subprocess, "Popen", reject_spawn)

    with pytest.raises(LocalEvidenceUnavailableError) as captured:
        _search_public_contract(workspace)

    assert str(captured.value) == "ast-grep is unavailable for local evidence search"
    assert "private" not in str(captured.value)


def test_ast_grep_real_subprocess_inherits_snapshot_staging_descriptor(tmp_path: Path) -> None:
    """The child can use both secure cwd and descriptor-addressed snapshot input."""
    root = tmp_path / "repo"
    cache = tmp_path / "cache"
    source = root / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("snapshot-bytes", encoding="utf-8")

    with source_snapshot(
        root,
        ["services/demo/example.py"],
        cache_dir=cache,
        max_files=1,
        max_file_bytes=1024,
        max_total_bytes=1024,
    ) as snapshot:
        staged_source = snapshot.root / "services" / "demo" / "example.py"
        snapshot_root = snapshot.root
        stdout, stderr = ast_process._run_ast_grep(
            [
                sys.executable,
                "-c",
                (
                    "from pathlib import Path; import sys; "
                    "print(Path('services/demo/example.py').read_text() + ':' + "
                    "Path(sys.argv[1]).read_text())"
                ),
                str(staged_source),
            ],
            cwd=snapshot.root,
            timeout_seconds=5,
            pass_fds=snapshot.inherited_fds,
        )

        assert stdout == b"snapshot-bytes:snapshot-bytes\n"
        assert stderr == b""

    assert not snapshot_root.exists()
    assert not list(cache.glob(".source-snapshot.*"))
