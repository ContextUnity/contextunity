"""Code Map verification cross-process and lock-lifecycle tests."""

from __future__ import annotations

import asyncio
import fcntl
import os
import signal
import sys
import time
from collections.abc import Callable
from pathlib import Path
from subprocess import Popen, TimeoutExpired
from typing import Protocol

import pytest

from contextunity.forge.workspace import code_map_currentness, code_map_verification
from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map_request import QueryRequest
from contextunity.forge.workspace.code_map_verification_generation import (
    GenerationVerifier,
    verify,
)
from contextunity.forge.workspace.code_map_verification_receipts import verify_database
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.identity import LocalWorkspace

_CHILD_RUNNER = (
    "import runpy, sys; "
    "namespace = runpy.run_path(sys.argv[1]); "
    "namespace['_CHILD_HELPERS'][sys.argv[2]](*sys.argv[3:])"
)


class _Process(Protocol):
    @property
    def returncode(self) -> int | None: ...

    def poll(self) -> int | None: ...

    def wait(self, timeout: float | None = None) -> int: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...


class _PollRaisingProcess:
    def __init__(self) -> None:
        self._process: Popen[bytes] = Popen(
            [sys.executable, "-c", "import signal; signal.pause()"],
        )
        self.kill_called = False

    @property
    def returncode(self) -> int | None:
        return self._process.returncode

    def poll(self) -> int | None:
        raise OSError("injected poll failure")

    def wait(self, timeout: float | None = None) -> int:
        return self._process.wait(timeout=timeout)

    def terminate(self) -> None:
        self._process.terminate()

    def kill(self) -> None:
        self.kill_called = True
        self._process.kill()


def _write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _workspace(root: Path, workspace_id: str = "verification-receipt") -> LocalWorkspace:
    return LocalWorkspace(root, root, root / ".cache", workspace_id)


def _prepare(root: Path) -> LocalWorkspace:
    _write(root, "services/demo/worker.py", "def target() -> None: pass\n")
    workspace = _workspace(root)
    workspace.cache_dir.mkdir(mode=0o700)
    database = code_map_currentness.index_database(workspace)
    index_builder.build(root, database, force=True)
    return workspace


def _verify_in_process(root: str, workspace_id: str, counter: str) -> None:
    """Count complete validators from forked processes without sharing Python state."""
    workspace = _workspace(Path(root), workspace_id)

    def counted_verify(
        workspace: LocalWorkspace,
        revision: tuple[str, str],
        generation: code_map_verification.DatabaseGeneration,
        *,
        check: Callable[[], None] | None = None,
        request: QueryRequest | None = None,
    ) -> code_map_verification.VerifiedGeneration:
        descriptor = os.open(counter, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(descriptor, b"1")
        finally:
            os.close(descriptor)
        return verify_database(workspace, revision, generation, check=check, request=request)

    verifier: GenerationVerifier = counted_verify
    verified = asyncio.run(verify(workspace, verifier=verifier))
    assert verified.source_current


def _crash_with_verification_lock(lock_path: str) -> None:
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    os.fchmod(descriptor, 0o600)
    fcntl.flock(descriptor, fcntl.LOCK_EX)
    os._exit(0)


def _stop_with_verification_lock(
    lock_path: str, ready_descriptor: str, command_descriptor: str
) -> None:
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        os.write(int(ready_descriptor), b"1")
        if os.read(int(command_descriptor), 1) == b"S":
            os.kill(os.getpid(), signal.SIGSTOP)
    finally:
        os.close(int(ready_descriptor))
        os.close(int(command_descriptor))
        os.close(descriptor)


async def _read_lock_holder_ready(descriptor: int) -> None:
    loop = asyncio.get_running_loop()
    ready = loop.create_future()

    def receive_ready_signal() -> None:
        if not ready.done():
            ready.set_result(os.read(descriptor, 1))

    loop.add_reader(descriptor, receive_ready_signal)
    try:
        async with asyncio.timeout(5):
            assert await ready == b"1"
    finally:
        loop.remove_reader(descriptor)
        os.close(descriptor)


_CHILD_HELPERS = {
    "_verify_in_process": _verify_in_process,
    "_crash_with_verification_lock": _crash_with_verification_lock,
    "_stop_with_verification_lock": _stop_with_verification_lock,
}


async def _assert_process_stopped(process: Popen[bytes]) -> None:
    assert process.pid is not None
    deadline = time.monotonic() + 1
    while True:
        observed_pid, status = os.waitpid(process.pid, os.WNOHANG | os.WUNTRACED)
        if observed_pid == process.pid:
            assert os.WIFSTOPPED(status)
            assert os.WSTOPSIG(status) == signal.SIGSTOP
            return
        if time.monotonic() >= deadline:
            pytest.fail("lock holder did not stop within one second")
        await asyncio.sleep(0)


def _run_child_helper(helper: str, *args: str, pass_fds: tuple[int, ...] = ()) -> Popen[bytes]:
    return Popen(
        [sys.executable, "-c", _CHILD_RUNNER, str(Path(__file__)), helper, *args],
        pass_fds=pass_fds,
    )


def _kill_and_reap_process(process: _Process, timeout: float) -> None:
    try:
        running = process.poll() is None
    except OSError:
        running = True

    if running:
        try:
            process.kill()
        except ProcessLookupError:
            pass
    process.wait(timeout=timeout)


def _assert_process_exit(process: _Process, timeout: float = 10) -> None:
    try:
        try:
            process.wait(timeout=timeout)
        except TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=timeout)
            except TimeoutExpired:
                process.kill()
                process.wait(timeout=timeout)
            pytest.fail(f"verification process did not exit within {timeout:g} seconds")
        assert process.returncode == 0
    except BaseException as primary_error:
        try:
            _kill_and_reap_process(process, timeout)
        except BaseException as cleanup_error:
            primary_error.add_note(f"process cleanup failed: {cleanup_error!r}")
        raise
    else:
        _kill_and_reap_process(process, timeout)


def test_process_cleanup_kills_and_reaps_when_poll_raises() -> None:
    process = _PollRaisingProcess()
    try:
        with pytest.raises(pytest.fail.Exception, match="did not exit"):
            _assert_process_exit(process, timeout=0.01)
    finally:
        if process.returncode is None:
            process.kill()
            process.wait(timeout=1)

    assert process.kill_called
    assert process.returncode == -signal.SIGTERM


def test_eight_processes_coalesce_full_validation_for_one_exact_generation(
    tmp_path: Path,
) -> None:
    workspace = _prepare(tmp_path)
    counter = tmp_path / "validator-count"
    processes = [
        _run_child_helper("_verify_in_process", str(tmp_path), workspace.workspace_id, str(counter))
        for _ in range(8)
    ]
    for process in processes:
        _assert_process_exit(process)

    assert counter.read_bytes() == b"1"


def test_process_restart_reuses_the_exact_receipt(tmp_path: Path) -> None:
    workspace = _prepare(tmp_path)
    counter = tmp_path / "validator-count"
    for _ in range(2):
        process = _run_child_helper(
            "_verify_in_process", str(tmp_path), workspace.workspace_id, str(counter)
        )
        _assert_process_exit(process)

    assert counter.read_bytes() == b"1"


def test_crashed_lock_holder_releases_cross_process_verifier(tmp_path: Path) -> None:
    workspace = _prepare(tmp_path)
    lock_path = workspace.cache_dir / "code-map-verification-lock"
    process = _run_child_helper("_crash_with_verification_lock", str(lock_path))
    _assert_process_exit(process)

    assert asyncio.run(code_map_verification.verify(workspace)).source_current


@pytest.mark.asyncio
async def test_sigstop_lock_holder_fails_within_the_bounded_wait(
    tmp_path: Path,
) -> None:
    workspace = _prepare(tmp_path)
    lock_path = workspace.cache_dir / "code-map-verification-lock"
    ready_reader, ready_writer = os.pipe()
    command_reader, command_writer = os.pipe()
    process = _run_child_helper(
        "_stop_with_verification_lock",
        str(lock_path),
        str(ready_writer),
        str(command_reader),
        pass_fds=(ready_writer, command_reader),
    )
    os.close(ready_writer)
    os.close(command_reader)
    control_writer = os.dup(command_writer)
    os.close(command_writer)
    command_sent = False
    try:
        await _read_lock_holder_ready(ready_reader)
        assert process.pid is not None
        with pytest.raises(OSError):
            os.write(command_writer, b"S")
        os.write(control_writer, b"S")
        os.close(control_writer)
        command_sent = True
        await _assert_process_stopped(process)
        started = time.monotonic()
        with pytest.raises(LocalEvidenceUnavailableError, match="lock is unavailable"):
            await code_map_verification.verify(workspace)
        assert time.monotonic() - started < 3
    finally:
        primary_error = sys.exception()
        cleanup_error: BaseException | None = None
        try:
            if not command_sent:
                os.write(control_writer, b"X")
                os.close(control_writer)
            assert process.pid is not None
            os.kill(process.pid, signal.SIGCONT)
        except BaseException as error:
            cleanup_error = error
        finally:
            try:
                _assert_process_exit(process, timeout=1)
            except BaseException as error:
                if cleanup_error is None:
                    cleanup_error = error
                else:
                    cleanup_error.add_note(f"process reap also failed: {error!r}")
        if cleanup_error is not None:
            if primary_error is None:
                raise cleanup_error
            primary_error.add_note(f"process cleanup failed: {cleanup_error!r}")
