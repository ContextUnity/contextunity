"""Cross-process Forge MCP admission and async-dispatch regressions."""

from __future__ import annotations

import asyncio
import fcntl
import json
import multiprocessing
import os
import signal
import sys
import threading
import time
from contextlib import AsyncExitStack
from pathlib import Path
from types import SimpleNamespace
from typing import Protocol

import pytest
from fastmcp import FastMCP
from fastmcp.client import Client, PythonStdioTransport
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import McpError

from contextunity.forge.mcp.capacity import (
    TOOL_RESOURCE_CLASSES,
    CapacitySettings,
    ForgeMcpAdmissionStateError,
    ForgeMcpCapacityError,
    ForgeMcpCapacityMiddleware,
    ForgeMcpCapacityProfileError,
    McpCapacityAdmission,
    ToolResourceClass,
)
from contextunity.forge.mcp.errors import ContextUnityMcpErrorMiddleware


def _settings(
    runtime_dir: Path,
    *,
    global_limit: int = 1,
    heavy_limit: int = 1,
    long_poll_limit: int = 1,
) -> CapacitySettings:
    runtime_dir.mkdir(mode=0o700, exist_ok=True)
    return CapacitySettings(
        runtime_dir=runtime_dir,
        global_limit=global_limit,
        heavy_limit=heavy_limit,
        long_poll_limit=long_poll_limit,
    )


class _ProcessEvent(Protocol):
    def set(self) -> None: ...

    def wait(self, timeout: float | None = None) -> bool: ...


class _ProcessBarrier(Protocol):
    def wait(self, timeout: float | None = None) -> int: ...


def _runtime_request_id(client: object) -> int:
    session = getattr(client, "session", None)
    request_id = getattr(session, "_request_id", None)
    if not isinstance(request_id, int):
        raise RuntimeError("FastMCP client session does not expose an integer request ID")
    return request_id


def _hold_process_slot(runtime_dir: str, ready: _ProcessEvent) -> None:
    admission = McpCapacityAdmission(_settings(Path(runtime_dir)))
    lease = admission.acquire("get_doc_job_status")
    ready.set()
    threading.Event().wait()
    lease.release()


def _start_transport_with_profile(
    transport: str,
    runtime_dir: str,
    global_limit: int,
    heavy_limit: int,
    long_poll_limit: int,
    result: multiprocessing.Queue[str],
    ready: _ProcessEvent,
    release: _ProcessEvent,
) -> None:
    """Start one actual Forge transport root without binding a network socket."""
    os.environ.update(
        {
            "CU_FORGE_MCP_RUNTIME_DIR": runtime_dir,
            "CU_FORGE_MCP_CAPACITY_GLOBAL": str(global_limit),
            "CU_FORGE_MCP_CAPACITY_HEAVY": str(heavy_limit),
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": str(long_poll_limit),
            "CU_FORGE_MCP_BEARER": "test-bearer",
        }
    )
    try:
        from contextunity.forge.mcp import server

        def hold_started_server(*_args: object, **_kwargs: object) -> None:
            started_server = server.mcp if transport == "http" else server.local_mcp
            assert isinstance(started_server.middleware[-1], ForgeMcpCapacityMiddleware)
            assert started_server.middleware[-1].admission is server._capacity_admission  # pyright: ignore[reportPrivateUsage]
            lease = server._capacity_admission.acquire("get_doc_job_status")  # pyright: ignore[reportPrivateUsage]
            result.put("started")
            ready.set()
            assert release.wait(timeout=5)
            lease.release()

        if transport == "http":
            server.mcp.run = hold_started_server  # type: ignore[method-assign]
            server.run("http")
            return
        if transport == "stdio":
            import contextunity.forge.__main__ as forge_main

            local_mcp = server.local_mcp
            local_mcp.run = hold_started_server  # type: ignore[method-assign]
            read_fd, write_fd = os.pipe()
            try:
                os.write(write_fd, forge_main._SUPERVISED_STDIO_SIGNAL)  # pyright: ignore[reportPrivateUsage]
                forge_main._run_mcp([f"--supervised-stdio-fd={read_fd}"])  # pyright: ignore[reportPrivateUsage]
            finally:
                os.close(write_fd)
            return
        raise AssertionError(f"Unsupported production transport root: {transport}")
    except ForgeMcpCapacityProfileError:
        result.put("profile-rejected")


def _contend_for_slot_until_owner_dies(
    runtime_dir: str,
    attempted: _ProcessEvent,
    result: multiprocessing.Queue[str],
) -> None:
    """Keep a real spawned contender attempting acquisition across owner death."""
    admission = McpCapacityAdmission(_settings(Path(runtime_dir)))
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            lease = admission.acquire("get_doc_job_status")
        except ForgeMcpCapacityError:
            attempted.set()
            time.sleep(0.01)
            continue
        lease.release()
        result.put("acquired")
        return
    result.put("timed-out")


def _hold_first_use_heavy_slot(
    runtime_dir: str,
    barrier: _ProcessBarrier,
    acquired: _ProcessEvent,
    release: _ProcessEvent,
) -> None:
    assert barrier.wait(timeout=5) >= 0
    admission = McpCapacityAdmission(
        CapacitySettings(
            Path(runtime_dir),
            global_limit=2,
            heavy_limit=2,
            long_poll_limit=1,
        )
    )
    deadline = time.monotonic() + 5
    while True:
        try:
            lease = admission.acquire("ast_grep_search")
        except ForgeMcpCapacityError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)
            continue
        break
    acquired.set()
    assert release.wait(timeout=5)
    lease.release()


def _wait_for_snapshot_slot(
    runtime_dir: str,
    acquired: _ProcessEvent,
    release: _ProcessEvent,
) -> None:
    admission = McpCapacityAdmission(_settings(Path(runtime_dir)))
    lease = asyncio.run(admission.acquire_for_request("code_map_query"))
    acquired.set()
    assert release.wait(timeout=5)
    lease.release()


def _hold_snapshot_queue_lock(
    runtime_dir: str,
    ready: _ProcessEvent,
    release: _ProcessEvent,
) -> None:
    path = Path(runtime_dir) / "mcp-admission" / "snapshot-queue.lock"
    descriptor = os.open(path, os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        ready.set()
        assert release.wait(timeout=5)
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


def _probe_generic_admission(runtime_dir: str, result: multiprocessing.Queue[str]) -> None:
    try:
        lease = McpCapacityAdmission(_settings(Path(runtime_dir))).acquire("get_doc_job_status")
    except ForgeMcpCapacityError:
        result.put("capacity")
        return
    lease.release()
    result.put("acquired")


async def _wait_for_snapshot_tickets(runtime_dir: Path, expected: int) -> None:
    deadline = time.monotonic() + 5
    tickets = runtime_dir / "mcp-admission"
    while time.monotonic() < deadline:
        if len(list(tickets.glob("snapshot-ticket-*"))) == expected:
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"expected {expected} snapshot tickets")


def test_concurrent_first_use_creates_shared_admission_directory(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "previously-missing" / "runtime"
    context = multiprocessing.get_context("spawn")
    barrier = context.Barrier(3)
    release = context.Event()
    acquired = [context.Event(), context.Event()]
    processes = [
        context.Process(
            target=_hold_first_use_heavy_slot,
            args=(str(runtime_dir), barrier, ready, release),
        )
        for ready in acquired
    ]

    try:
        for process in processes:
            process.start()
        assert barrier.wait(timeout=5) >= 0
        assert all(ready.wait(timeout=5) for ready in acquired)
    finally:
        release.set()
        for process in processes:
            process.join(timeout=5)

    assert all(not process.is_alive() and process.exitcode == 0 for process in processes)
    slot_files = list((runtime_dir / "mcp-admission").iterdir())
    assert {path.name for path in slot_files} == {
        "global-00.lock",
        "global-01.lock",
        "heavy-00.lock",
        "heavy-01.lock",
        "profile.lock",
        "snapshot-queue.lock",
    }
    assert all(path.read_bytes() == b"" for path in slot_files if path.name != "profile.lock")


def test_generic_admission_rejects_while_another_process_holds_queue_lock(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    admission = McpCapacityAdmission(_settings(runtime_dir))
    lease = admission.acquire("get_doc_job_status")
    lease.release()
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    release = context.Event()
    result = context.Queue()
    holder = context.Process(
        target=_hold_snapshot_queue_lock,
        args=(str(runtime_dir), ready, release),
    )
    probe = context.Process(target=_probe_generic_admission, args=(str(runtime_dir), result))
    try:
        holder.start()
        assert ready.wait(timeout=5)
        assert holder.pid is not None
        os.kill(holder.pid, signal.SIGSTOP)
        probe.start()
        assert result.get(timeout=2) == "capacity"
        probe.join(timeout=5)
        assert probe.exitcode == 0
    finally:
        if holder.is_alive() and holder.pid is not None:
            os.kill(holder.pid, signal.SIGCONT)
        release.set()
        for process in (holder, probe):
            if process.is_alive():
                process.join(timeout=5)
            if process.is_alive():
                process.terminate()
                process.join(timeout=5)


@pytest.mark.parametrize("first_transport,second_transport", [("http", "stdio"), ("stdio", "http")])
def test_transport_startup_rejects_incompatible_capacity_profile_before_slot_claim(
    tmp_path: Path,
    first_transport: str,
    second_transport: str,
) -> None:
    runtime_dir = tmp_path / "runtime"
    context = multiprocessing.get_context("spawn")
    first_result = context.Queue()
    first_ready = context.Event()
    first_release = context.Event()
    first = context.Process(
        target=_start_transport_with_profile,
        args=(first_transport, str(runtime_dir), 1, 1, 1, first_result, first_ready, first_release),
        name=f"{first_transport}-first",
    )
    result = context.Queue()
    second_ready = context.Event()
    second_release = context.Event()
    second = context.Process(
        target=_start_transport_with_profile,
        args=(second_transport, str(runtime_dir), 2, 1, 1, result, second_ready, second_release),
        name=f"{second_transport}-after-{first_transport}",
    )
    try:
        first.start()
        assert first_result.get(timeout=5) == "started"
        assert first_ready.wait(timeout=5)
        second.start()
        assert result.get(timeout=5) == "profile-rejected"
        second.join(timeout=5)
        assert second.exitcode == 0
        assert (runtime_dir / "mcp-admission" / "profile.lock").read_text() == "v1:1:1:1\n"
        with pytest.raises(ForgeMcpCapacityError):
            McpCapacityAdmission(_settings(runtime_dir)).acquire("get_doc_job_status")
    finally:
        first_release.set()
        first.join(timeout=5)
        if second.is_alive():
            second.terminate()
            second.join(timeout=5)


def test_transport_startup_with_same_profile_shares_available_slots(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    context = multiprocessing.get_context("spawn")
    first_result = context.Queue()
    first_ready = context.Event()
    first_release = context.Event()
    second_result = context.Queue()
    second_ready = context.Event()
    second_release = context.Event()
    processes = [
        context.Process(
            target=_start_transport_with_profile,
            args=(
                "http" if index == 0 else "stdio",
                str(runtime_dir),
                2,
                1,
                1,
                result,
                ready,
                release,
            ),
        )
        for index, (result, ready, release) in enumerate(
            (
                (first_result, first_ready, first_release),
                (second_result, second_ready, second_release),
            )
        )
    ]
    try:
        for process in processes:
            process.start()
        assert first_result.get(timeout=5) == "started"
        assert second_result.get(timeout=5) == "started"
        assert first_ready.wait(timeout=5)
        assert second_ready.wait(timeout=5)
    finally:
        first_release.set()
        second_release.set()
        for process in processes:
            process.join(timeout=5)
            if process.is_alive():
                process.terminate()
                process.join(timeout=5)
    assert all(process.exitcode == 0 for process in processes)


def test_contender_already_acquiring_takes_over_when_owner_process_dies(tmp_path: Path) -> None:
    """Kernel flock release admits an already-contending spawned process after SIGTERM."""
    runtime_dir = tmp_path / "runtime"
    context = multiprocessing.get_context("spawn")
    holder_ready = context.Event()
    contender_attempted = context.Event()
    result = context.Queue()
    holder = context.Process(target=_hold_process_slot, args=(str(runtime_dir), holder_ready))
    contender = context.Process(
        target=_contend_for_slot_until_owner_dies,
        args=(str(runtime_dir), contender_attempted, result),
    )
    try:
        holder.start()
        assert holder_ready.wait(timeout=5)
        contender.start()
        assert contender_attempted.wait(timeout=5)
        holder.terminate()
        holder.join(timeout=5)
        assert holder.exitcode is not None and not holder.is_alive()
        assert result.get(timeout=5) == "acquired"
        contender.join(timeout=5)
        assert contender.exitcode == 0
    finally:
        for process in (holder, contender):
            if process.is_alive():
                process.terminate()
                process.join(timeout=5)
    slot_files = list((runtime_dir / "mcp-admission").iterdir())
    assert all(path.read_bytes() == b"" for path in slot_files if path.name != "profile.lock")


def test_global_slot_is_cross_process_and_process_death_releases_it(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    settings = _settings(runtime_dir)
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    process = context.Process(target=_hold_process_slot, args=(str(runtime_dir), ready))
    process.start()
    assert ready.wait(timeout=5)
    admission = McpCapacityAdmission(settings)
    with pytest.raises(ForgeMcpCapacityError):
        admission.acquire("get_doc_job_status")

    process.terminate()
    process.join(timeout=5)
    assert not process.is_alive()
    lease = admission.acquire("get_doc_job_status")
    lease.release()


def test_admission_securely_creates_missing_runtime_directory(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    admission = McpCapacityAdmission(
        CapacitySettings(runtime_dir, global_limit=1, heavy_limit=1, long_poll_limit=1)
    )

    lease = admission.acquire("get_doc_job_status")
    lease.release()

    assert runtime_dir.stat().st_mode & 0o777 == 0o700
    assert (runtime_dir / "mcp-admission" / "global-00.lock").stat().st_mode & 0o777 == 0o600


def test_class_rejection_releases_global_slot_without_stale_records(tmp_path: Path) -> None:
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime", global_limit=2))
    heavy = admission.acquire("ast_grep_search")
    with pytest.raises(ForgeMcpCapacityError):
        admission.acquire("code_map_prove_removal")

    standard = admission.acquire("get_doc_job_status")
    standard.release()
    heavy.release()
    slot_files = list((tmp_path / "runtime" / "mcp-admission").iterdir())
    assert slot_files
    assert all(path.read_bytes() == b"" for path in slot_files if path.name != "profile.lock")


@pytest.mark.parametrize(
    "bad_state",
    [
        "runtime-symlink",
        "intermediate-symlink",
        "runtime-mode",
        "admission-mode",
        "slot-mode",
    ],
)
def test_admission_state_validation_fails_closed(tmp_path: Path, bad_state: str) -> None:
    target = tmp_path / "target"
    target.mkdir()
    runtime_dir = tmp_path / "runtime"
    if bad_state == "runtime-symlink":
        runtime_dir.symlink_to(target, target_is_directory=True)
    elif bad_state == "intermediate-symlink":
        intermediate = tmp_path / "intermediate"
        intermediate.symlink_to(target, target_is_directory=True)
        runtime_dir = intermediate / "runtime"
    else:
        runtime_dir.mkdir(mode=0o700)
        runtime_dir.chmod(0o755 if bad_state == "runtime-mode" else 0o700)
        if bad_state != "runtime-mode":
            admission_dir = runtime_dir / "mcp-admission"
            admission_dir.mkdir(mode=0o700)
            admission_dir.chmod(0o755 if bad_state == "admission-mode" else 0o700)
            if bad_state == "slot-mode":
                slot = admission_dir / "global-00.lock"
                slot.touch(mode=0o644)
                slot.chmod(0o644)
    admission = McpCapacityAdmission(
        CapacitySettings(runtime_dir, global_limit=1, heavy_limit=1, long_poll_limit=1)
    )
    with pytest.raises(ForgeMcpAdmissionStateError):
        admission.acquire("get_doc_job_status")
    if bad_state == "runtime-mode":
        assert runtime_dir.stat().st_mode & 0o777 == 0o755
    if bad_state != "slot-mode" and runtime_dir.exists() and not runtime_dir.is_symlink():
        assert not list(runtime_dir.rglob("*.lock"))


@pytest.mark.asyncio
async def test_middleware_finally_releases_slots_after_tool_error(tmp_path: Path) -> None:
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime"))
    middleware = ForgeMcpCapacityMiddleware(admission)
    context = SimpleNamespace(message=SimpleNamespace(name="get_doc_job_status"))

    async def fail(_context: object) -> object:
        raise RuntimeError("tool failed")

    with pytest.raises(RuntimeError, match="tool failed"):
        await middleware.on_call_tool(context, fail)  # type: ignore[arg-type]
    lease = admission.acquire("get_doc_job_status")
    lease.release()


@pytest.mark.asyncio
async def test_capacity_error_is_typed_retryable_and_connection_safe(tmp_path: Path) -> None:
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime"))
    held = admission.acquire("get_doc_job_status")
    capacity = ForgeMcpCapacityMiddleware(admission)
    errors = ContextUnityMcpErrorMiddleware()
    context = SimpleNamespace(message=SimpleNamespace(name="get_doc_job_status"))

    async def succeed(_context: object) -> object:
        return object()

    async def call_capacity(inner_context: object) -> object:
        return await capacity.on_call_tool(inner_context, succeed)  # type: ignore[arg-type]

    with pytest.raises(ToolError) as captured:
        await errors.on_call_tool(context, call_capacity)  # type: ignore[arg-type]
    payload = json.loads(str(captured.value))
    assert payload == {
        "error_code": "FORGE_MCP_CAPACITY",
        "message": "Forge MCP capacity is temporarily exhausted",
        "remedy": "Retry after 100-500 ms with randomized jitter.",
        "retryable": True,
    }
    held.release()
    lease = admission.acquire("get_doc_job_status")
    lease.release()


@pytest.mark.asyncio
async def test_code_map_global_wait_cancellation_never_invokes_handler(tmp_path: Path) -> None:
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime"))
    held = admission.acquire("get_doc_job_status")
    middleware = ForgeMcpCapacityMiddleware(admission)
    context = SimpleNamespace(message=SimpleNamespace(name="code_map_query"))
    invoked = False

    async def handler(_context: object) -> object:
        nonlocal invoked
        invoked = True
        return object()

    waiting = asyncio.create_task(middleware.on_call_tool(context, handler))  # type: ignore[arg-type]
    await asyncio.sleep(0)
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    assert invoked is False
    held.release()
    lease = admission.acquire("get_doc_job_status")
    lease.release()
    lease = admission.acquire("code_map_query")
    lease.release()


@pytest.mark.asyncio
async def test_snapshot_waiter_receives_next_global_slot_before_sustained_generic_arrivals(
    tmp_path: Path,
) -> None:
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime"))
    held = admission.acquire("get_doc_job_status")
    waiting = asyncio.create_task(admission.acquire_for_request("code_map_query"))
    await _wait_for_snapshot_tickets(tmp_path / "runtime", 1)

    for _ in range(20):
        with pytest.raises(ForgeMcpCapacityError):
            admission.acquire("get_doc_job_status")
        with pytest.raises(ForgeMcpCapacityError):
            admission.acquire("ast_grep_search")

    held.release()
    snapshot = await asyncio.wait_for(waiting, timeout=2)
    with pytest.raises(ForgeMcpCapacityError):
        admission.acquire("get_doc_job_status")
    snapshot.release()
    lease = admission.acquire("get_doc_job_status")
    lease.release()


@pytest.mark.asyncio
async def test_cancelling_head_snapshot_ticket_unblocks_the_next_waiter(tmp_path: Path) -> None:
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime"))
    held = admission.acquire("get_doc_job_status")
    head = asyncio.create_task(admission.acquire_for_request("code_map_query"))
    await _wait_for_snapshot_tickets(tmp_path / "runtime", 1)
    next_waiter = asyncio.create_task(admission.acquire_for_request("code_map_query"))
    await _wait_for_snapshot_tickets(tmp_path / "runtime", 2)

    head.cancel()
    with pytest.raises(asyncio.CancelledError):
        await head
    await _wait_for_snapshot_tickets(tmp_path / "runtime", 1)
    held.release()
    lease = await asyncio.wait_for(next_waiter, timeout=2)
    lease.release()
    await _wait_for_snapshot_tickets(tmp_path / "runtime", 0)


@pytest.mark.asyncio
async def test_cancelling_middle_snapshot_ticket_preserves_fifo_order(tmp_path: Path) -> None:
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime"))
    held = admission.acquire("get_doc_job_status")
    first = asyncio.create_task(admission.acquire_for_request("code_map_query"))
    await _wait_for_snapshot_tickets(tmp_path / "runtime", 1)
    middle = asyncio.create_task(admission.acquire_for_request("code_map_query"))
    await _wait_for_snapshot_tickets(tmp_path / "runtime", 2)
    last = asyncio.create_task(admission.acquire_for_request("code_map_query"))
    await _wait_for_snapshot_tickets(tmp_path / "runtime", 3)

    middle.cancel()
    with pytest.raises(asyncio.CancelledError):
        await middle
    held.release()
    first_lease = await asyncio.wait_for(first, timeout=2)
    assert not last.done()
    first_lease.release()
    last_lease = await asyncio.wait_for(last, timeout=2)
    last_lease.release()
    await _wait_for_snapshot_tickets(tmp_path / "runtime", 0)


@pytest.mark.asyncio
async def test_repeated_snapshot_cancellation_cleans_head_and_middle_tickets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp import capacity

    runtime_dir = tmp_path / "runtime"
    admission = McpCapacityAdmission(_settings(runtime_dir))
    held = admission.acquire("get_doc_job_status")
    head = asyncio.create_task(admission.acquire_for_request("code_map_query"))
    await _wait_for_snapshot_tickets(runtime_dir, 1)
    middle = asyncio.create_task(admission.acquire_for_request("code_map_query"))
    await _wait_for_snapshot_tickets(runtime_dir, 2)
    last = asyncio.create_task(admission.acquire_for_request("code_map_query"))
    await _wait_for_snapshot_tickets(runtime_dir, 3)
    head_ticket, middle_ticket, _last_ticket = sorted(
        path.name for path in (runtime_dir / "mcp-admission").glob("snapshot-ticket-*")
    )
    head_cleanup_started = threading.Event()
    middle_cleanup_started = threading.Event()
    discard_ticket = capacity.discard_snapshot_ticket

    def observed_discard(*args: object) -> bool:
        ticket_name = args[1]
        assert isinstance(ticket_name, str)
        if ticket_name == head_ticket:
            head_cleanup_started.set()
        if ticket_name == middle_ticket:
            middle_cleanup_started.set()
        return discard_ticket(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(capacity, "discard_snapshot_ticket", observed_discard)
    context = multiprocessing.get_context("spawn")
    lock_ready = context.Event()
    lock_release = context.Event()
    lock_holder = context.Process(
        target=_hold_snapshot_queue_lock,
        args=(str(runtime_dir), lock_ready, lock_release),
    )
    try:
        lock_holder.start()
        assert lock_ready.wait(timeout=5)
        head.cancel()
        assert await asyncio.to_thread(head_cleanup_started.wait, 2)
        head.cancel()
        middle.cancel()
        assert await asyncio.to_thread(middle_cleanup_started.wait, 2)
        middle.cancel()
        await asyncio.sleep(0)
        assert not head.done()
        assert not middle.done()
        lock_release.set()
        lock_holder.join(timeout=5)
        assert lock_holder.exitcode == 0
        with pytest.raises(asyncio.CancelledError):
            await head
        with pytest.raises(asyncio.CancelledError):
            await middle
        await _wait_for_snapshot_tickets(runtime_dir, 1)
        held.release()
        last_lease = await asyncio.wait_for(last, timeout=2)
        last_lease.release()
        lease = admission.acquire("get_doc_job_status")
        lease.release()
        snapshot = await admission.acquire_for_request("code_map_query")
        snapshot.release()
    finally:
        lock_release.set()
        if lock_holder.is_alive():
            lock_holder.terminate()
            lock_holder.join(timeout=5)


@pytest.mark.asyncio
async def test_snapshot_ticket_owner_death_is_reaped_before_global_admission(
    tmp_path: Path,
) -> None:
    runtime_dir = tmp_path / "runtime"
    admission = McpCapacityAdmission(_settings(runtime_dir))
    held = admission.acquire("get_doc_job_status")
    context = multiprocessing.get_context("spawn")
    acquired = context.Event()
    release = context.Event()
    process = context.Process(
        target=_wait_for_snapshot_slot,
        args=(str(runtime_dir), acquired, release),
    )
    try:
        process.start()
        await _wait_for_snapshot_tickets(runtime_dir, 1)
        process.terminate()
        process.join(timeout=5)
        assert process.exitcode is not None and not process.is_alive()
        held.release()
        lease = await asyncio.wait_for(admission.acquire_for_request("code_map_query"), timeout=2)
        lease.release()
        await _wait_for_snapshot_tickets(runtime_dir, 0)
    finally:
        release.set()
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)


@pytest.mark.asyncio
async def test_two_process_snapshot_waiter_precedes_later_generic_admission(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    admission = McpCapacityAdmission(_settings(runtime_dir))
    held = admission.acquire("get_doc_job_status")
    context = multiprocessing.get_context("spawn")
    acquired = context.Event()
    release = context.Event()
    process = context.Process(
        target=_wait_for_snapshot_slot,
        args=(str(runtime_dir), acquired, release),
    )
    try:
        process.start()
        await _wait_for_snapshot_tickets(runtime_dir, 1)
        for _ in range(10):
            with pytest.raises(ForgeMcpCapacityError):
                admission.acquire("get_doc_job_status")
        held.release()
        assert await asyncio.to_thread(acquired.wait, 2)
        with pytest.raises(ForgeMcpCapacityError):
            admission.acquire("get_doc_job_status")
        release.set()
        process.join(timeout=5)
        assert process.exitcode == 0
        lease = admission.acquire("get_doc_job_status")
        lease.release()
    finally:
        release.set()
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)


@pytest.mark.asyncio
async def test_cancelled_snapshot_waiters_do_not_leak_descriptors(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    admission = McpCapacityAdmission(_settings(runtime_dir))
    held = admission.acquire("get_doc_job_status")
    before = len(os.listdir("/proc/self/fd"))
    for _ in range(10):
        waiting = asyncio.create_task(admission.acquire_for_request("code_map_query"))
        await _wait_for_snapshot_tickets(runtime_dir, 1)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        await _wait_for_snapshot_tickets(runtime_dir, 0)
    assert len(os.listdir("/proc/self/fd")) == before
    held.release()


@pytest.mark.asyncio
async def test_code_map_stdio_calls_wait_for_existing_global_slots(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    ready_dir = tmp_path / "ready"
    release_path = tmp_path / "release"
    helper = Path(__file__).parent / "support" / "mcp_capacity_stdio_server.py"
    environment = dict(os.environ)
    environment.update(
        {
            "CU_FORGE_MCP_RUNTIME_DIR": str(runtime_dir),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "1",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
        }
    )
    async with AsyncExitStack() as stack:
        clients = [
            await stack.enter_async_context(
                Client(
                    PythonStdioTransport(
                        helper,
                        python_cmd=sys.executable,
                        env=environment,
                    ),
                    timeout=10,
                )
            )
            for _ in range(5)
        ]
        calls = [
            asyncio.create_task(
                client.call_tool(
                    "code_map_query",
                    {
                        "call_id": f"map-{index}",
                        "ready_dir": str(ready_dir),
                        "release_path": str(release_path),
                    },
                )
            )
            for index, client in enumerate(clients)
        ]
        while len(list(ready_dir.glob("*"))) < 1:
            await asyncio.sleep(0.01)
        assert len(list(ready_dir.glob("*"))) == 1
        release_path.write_text("release", encoding="utf-8")
        results = await asyncio.gather(*calls)
    assert {result.data["call_id"] for result in results} == {f"map-{index}" for index in range(5)}


@pytest.mark.asyncio
async def test_cancellation_holds_slot_until_inflight_thread_finishes(tmp_path: Path) -> None:
    from contextunity.forge.workspace.jobs_api import (
        _run_sync,  # pyright: ignore[reportPrivateUsage]
    )

    admission = McpCapacityAdmission(_settings(tmp_path / "runtime"))
    middleware = ForgeMcpCapacityMiddleware(admission)
    context = SimpleNamespace(message=SimpleNamespace(name="get_doc_job_status"))
    started = threading.Event()
    finish = threading.Event()

    def blocking_read() -> None:
        started.set()
        assert finish.wait(timeout=5)

    async def call_next(_context: object) -> object:
        await _run_sync(blocking_read)
        return object()

    task = asyncio.create_task(middleware.on_call_tool(context, call_next))  # type: ignore[arg-type]
    assert await asyncio.to_thread(started.wait, 5)
    task.cancel()
    await asyncio.sleep(0)
    with pytest.raises(ForgeMcpCapacityError):
        admission.acquire("get_doc_job_status")
    task.cancel()
    await asyncio.sleep(0)
    with pytest.raises(ForgeMcpCapacityError):
        admission.acquire("get_doc_job_status")
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    lease = admission.acquire("get_doc_job_status")
    lease.release()


@pytest.mark.asyncio
async def test_workspace_event_repository_reads_do_not_run_on_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import jobs_api

    started = threading.Event()
    finish = threading.Event()
    event_loop_thread = threading.get_ident()

    class Repository:
        def read_events(self, **_kwargs: object) -> list[dict[str, object]]:
            assert threading.get_ident() != event_loop_thread
            started.set()
            assert finish.wait(timeout=5)
            return []

        def subscription_cursor(self, **_kwargs: object) -> int:
            assert threading.get_ident() != event_loop_thread
            return 0

    workspace = SimpleNamespace(workspace_id="workspace")
    monkeypatch.setattr(jobs_api, "_workspace", lambda: workspace)

    def open_repository(_workspace: object) -> Repository:
        return Repository()

    monkeypatch.setattr(jobs_api, "open_job_repository", open_repository)
    task = asyncio.create_task(jobs_api.read_workspace_job_events("subscription"))
    assert await asyncio.to_thread(started.wait, 5)
    ticked = False

    async def tick() -> None:
        nonlocal ticked
        await asyncio.sleep(0)
        ticked = True

    await tick()
    assert ticked
    finish.set()
    result = await task
    assert result.next_cursor == 0


@pytest.mark.asyncio
async def test_fastmcp_offloads_synchronous_tool_functions() -> None:
    server = FastMCP("sync-characterization")
    event_loop_thread = threading.get_ident()

    @server.tool
    def thread_identity() -> int:
        return threading.get_ident()

    _ = thread_identity
    result = await server.call_tool("thread_identity", {})
    assert json.loads(result.content[0].text) != event_loop_thread  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_resource_registry_exactly_matches_remote_and_local_catalogs() -> None:
    from contextunity.forge.mcp import server

    remote = {tool.name for tool in await server.mcp.list_tools(run_middleware=False)}
    local = {tool.name for tool in await server.local_mcp.list_tools(run_middleware=False)}
    assert set(TOOL_RESOURCE_CLASSES) == remote | local
    assert {
        name
        for name, resource in TOOL_RESOURCE_CLASSES.items()
        if resource is ToolResourceClass.HEAVY
    } == {"ast_grep_search", "code_map_prove_removal", "worktree"}
    assert {
        name
        for name, resource in TOOL_RESOURCE_CLASSES.items()
        if resource is ToolResourceClass.LONG_POLL
    } == {"read_workspace_job_events"}


@pytest.mark.asyncio
async def test_http_auth_rejects_before_capacity_acquisition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp import server

    acquired = False

    def acquire(_self: object, _tool_name: str) -> object:
        nonlocal acquired
        acquired = True
        raise AssertionError("capacity must not run before HTTP authorization")

    monkeypatch.setattr(McpCapacityAdmission, "acquire", acquire)
    monkeypatch.setattr(
        "fastmcp.server.dependencies.get_http_request",
        lambda: SimpleNamespace(headers={}),
    )
    with pytest.raises(ToolError, match="Authentication required"):
        await server.mcp.call_tool("get_doc_job_status", {"job_id": "missing"})
    assert acquired is False


def test_server_middleware_order_and_shared_capacity_instance() -> None:
    from contextunity.forge.mcp import server

    remote = server.mcp.middleware
    local = server.local_mcp.middleware
    assert [type(item).__name__ for item in remote] == [
        "ContextUnityMcpErrorMiddleware",
        "DereferenceRefsMiddleware",
        "ForgeMcpAuthMiddleware",
        "ForgeMcpCapacityMiddleware",
    ]
    assert [type(item).__name__ for item in local] == [
        "ContextUnityMcpErrorMiddleware",
        "DereferenceRefsMiddleware",
        "ForgeMcpCapacityMiddleware",
    ]
    assert remote[-1] is local[-1]
    assert os.name == "posix"


@pytest.mark.asyncio
async def test_three_stdio_clients_share_twelve_slots_and_survive_thirteenth_rejection(
    tmp_path: Path,
) -> None:
    runtime_dir = tmp_path / "runtime"
    ready_dir = tmp_path / "ready"
    release_path = tmp_path / "release"
    helper = Path(__file__).parent / "support" / "mcp_capacity_stdio_server.py"
    environment = dict(os.environ)
    environment.update(
        {
            "CU_FORGE_MCP_RUNTIME_DIR": str(runtime_dir),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
        }
    )

    async with AsyncExitStack() as stack:
        clients = [
            await stack.enter_async_context(
                Client(
                    PythonStdioTransport(
                        helper,
                        python_cmd=sys.executable,
                        env=environment,
                        cwd=str(Path(__file__).parents[3]),
                    ),
                    timeout=5,
                )
            )
            for _ in range(3)
        ]
        call_ids = [
            f"client-{client_index}-call-{call_index}"
            for client_index in range(3)
            for call_index in range(4)
        ]

        async def held_call(client_index: int, call_id: str):
            deadline = time.monotonic() + 5
            while True:
                try:
                    return await clients[client_index].call_tool(
                        "get_doc_job_status",
                        {
                            "call_id": call_id,
                            "ready_dir": str(ready_dir),
                            "release_path": str(release_path),
                        },
                    )
                except ToolError as error:
                    if "FORGE_MCP_CAPACITY" not in str(error) or time.monotonic() >= deadline:
                        raise
                    await asyncio.sleep(0.01)

        calls = [
            asyncio.create_task(held_call(index // 4, call_id))
            for index, call_id in enumerate(call_ids)
        ]
        deadline = time.monotonic() + 5
        while len(list(ready_dir.glob("*"))) < 12 and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        assert {path.name for path in ready_dir.glob("*")} == set(call_ids)

        started = time.monotonic()
        with pytest.raises(ToolError, match="FORGE_MCP_CAPACITY"):
            await asyncio.wait_for(
                clients[0].call_tool(
                    "get_doc_job_status",
                    {
                        "call_id": "overflow",
                        "ready_dir": str(ready_dir),
                        "release_path": str(release_path),
                    },
                ),
                timeout=1,
            )
        assert time.monotonic() - started < 1

        release_path.write_text("release", encoding="utf-8")
        results = await asyncio.gather(*calls)
        assert {result.data["call_id"] for result in results} == set(call_ids)
        follow_up = await clients[0].call_tool(
            "get_doc_job_status",
            {
                "call_id": "follow-up",
                "ready_dir": str(ready_dir),
                "release_path": str(release_path),
            },
        )
        assert follow_up.data == {"call_id": "follow-up"}


@pytest.mark.asyncio
async def test_cancelled_stdio_call_reuses_its_same_channel(tmp_path: Path) -> None:
    """Keep a cancellation notification local to its request, not the stdio transport."""
    runtime_dir = tmp_path / "runtime"
    ready_dir = tmp_path / "ready"
    release_path = tmp_path / "release"
    immediate_release = tmp_path / "immediate-release"
    immediate_release.write_text("release", encoding="utf-8")
    helper = Path(__file__).parent / "support" / "mcp_capacity_stdio_server.py"
    environment = dict(os.environ)
    environment.update(
        {
            "CU_FORGE_MCP_RUNTIME_DIR": str(runtime_dir),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "1",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
        }
    )

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[3]),
        ),
        timeout=5,
    ) as client:
        request_id = _runtime_request_id(client)
        cancelled = asyncio.create_task(
            client.call_tool(
                "get_doc_job_status",
                {
                    "call_id": "cancelled",
                    "ready_dir": str(ready_dir),
                    "release_path": str(release_path),
                },
            )
        )
        deadline = time.monotonic() + 5
        while not (ready_dir / "cancelled").exists() and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        assert (ready_dir / "cancelled").exists()
        await client.cancel(request_id, reason="test cancellation")
        with pytest.raises(McpError, match="Request cancelled"):
            await cancelled

        while True:
            try:
                follow_up = await client.call_tool(
                    "get_doc_job_status",
                    {
                        "call_id": "follow-up",
                        "ready_dir": str(ready_dir),
                        "release_path": str(immediate_release),
                    },
                )
            except ToolError as error:
                if time.monotonic() >= deadline:
                    raise error
                await asyncio.sleep(0.01)
                continue
            break

    assert follow_up.data == {"call_id": "follow-up"}


@pytest.mark.asyncio
async def test_stdio_clients_isolate_heavy_and_long_poll_capacity(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    ready_dir = tmp_path / "ready"
    release_path = tmp_path / "release"
    immediate_release = tmp_path / "immediate-release"
    immediate_release.write_text("release", encoding="utf-8")
    helper = Path(__file__).parent / "support" / "mcp_capacity_stdio_server.py"
    environment = dict(os.environ)
    environment.update(
        {
            "CU_FORGE_MCP_RUNTIME_DIR": str(runtime_dir),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
        }
    )

    async with AsyncExitStack() as stack:
        clients = [
            await stack.enter_async_context(
                Client(
                    PythonStdioTransport(
                        helper,
                        python_cmd=sys.executable,
                        env=environment,
                        cwd=str(Path(__file__).parents[3]),
                    ),
                    timeout=5,
                )
            )
            for _ in range(3)
        ]

        async def held_call(client_index: int, tool_name: str, call_id: str):
            deadline = time.monotonic() + 5
            while True:
                try:
                    return await clients[client_index].call_tool(
                        tool_name,
                        {
                            "call_id": call_id,
                            "ready_dir": str(ready_dir),
                            "release_path": str(release_path),
                        },
                    )
                except ToolError as error:
                    if "FORGE_MCP_CAPACITY" not in str(error) or time.monotonic() >= deadline:
                        raise
                    await asyncio.sleep(0.01)

        async def wait_until_ready(expected: set[str]) -> None:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if expected <= {path.name for path in ready_dir.glob("*")}:
                    return
                await asyncio.sleep(0.01)
            pytest.fail(f"calls did not enter admission: {sorted(expected)}")

        heavy_ids = {"heavy-0", "heavy-1"}
        heavy_calls = [
            asyncio.create_task(held_call(index, "ast_grep_search", call_id))
            for index, call_id in enumerate(sorted(heavy_ids))
        ]
        await wait_until_ready(heavy_ids)
        started = time.monotonic()
        with pytest.raises(ToolError, match="FORGE_MCP_CAPACITY"):
            await clients[2].call_tool(
                "ast_grep_search",
                {
                    "call_id": "heavy-overflow",
                    "ready_dir": str(ready_dir),
                    "release_path": str(release_path),
                },
            )
        assert time.monotonic() - started < 1

        standard = await clients[2].call_tool(
            "get_doc_job_status",
            {
                "call_id": "standard-during-heavy",
                "ready_dir": str(ready_dir),
                "release_path": str(immediate_release),
            },
        )
        assert standard.data == {"call_id": "standard-during-heavy"}

        long_poll_ids = {f"long-poll-{index}" for index in range(4)}
        long_poll_calls = [
            asyncio.create_task(
                held_call(index % len(clients), "read_workspace_job_events", call_id)
            )
            for index, call_id in enumerate(sorted(long_poll_ids))
        ]
        await wait_until_ready(long_poll_ids)
        started = time.monotonic()
        with pytest.raises(ToolError, match="FORGE_MCP_CAPACITY"):
            await clients[0].call_tool(
                "read_workspace_job_events",
                {
                    "call_id": "long-poll-overflow",
                    "ready_dir": str(ready_dir),
                    "release_path": str(release_path),
                },
            )
        assert time.monotonic() - started < 1

        release_path.write_text("release", encoding="utf-8")
        await asyncio.gather(*heavy_calls, *long_poll_calls)
        follow_up = await clients[0].call_tool(
            "read_workspace_job_events",
            {
                "call_id": "long-poll-follow-up",
                "ready_dir": str(ready_dir),
                "release_path": str(release_path),
            },
        )
    assert follow_up.data == {"call_id": "long-poll-follow-up"}
