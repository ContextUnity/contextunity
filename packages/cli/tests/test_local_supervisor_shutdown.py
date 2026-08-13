"""LocalSupervisor shutdown contracts."""

from __future__ import annotations

import asyncio
import contextvars
import gc
import subprocess
import sys
import threading
from collections.abc import Coroutine
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from contextunity.cli.local.supervisor import LocalSupervisor


@pytest.mark.asyncio
async def test_run_forever_shutdowns_on_cancellation(monkeypatch: pytest.MonkeyPatch) -> None:
    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor._shutdown_started = False
    shutdown_called = asyncio.Event()

    async def fake_run_embedded() -> None:
        await asyncio.Event().wait()

    async def fake_shutdown() -> None:
        shutdown_called.set()

    monkeypatch.setattr(supervisor, "_run_embedded", fake_run_embedded)
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)

    task = asyncio.create_task(supervisor.run_forever())
    await asyncio.sleep(0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert shutdown_called.is_set()


@pytest.mark.asyncio
async def test_mcp_mode_shutdowns_owned_processes_on_cancellation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor.mcp_brain_lease = None
    shutdown_called = asyncio.Event()
    started = asyncio.Event()

    async def fake_ensure_brain() -> bool:
        supervisor.mcp_brain_lease = SimpleNamespace(
            lease_id="writer-lease",
            write_enabled=True,
            release=lambda: None,
        )
        return False

    async def fake_shutdown() -> None:
        shutdown_called.set()

    def fake_start_forge_mcp(**_kwargs: object) -> None:
        started.set()

    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(supervisor, "start_forge_mcp", fake_start_forge_mcp)
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=False,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )

    task = asyncio.create_task(supervisor.run_mcp_forever())
    await asyncio.wait_for(started.wait(), timeout=1)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert shutdown_called.is_set()


@pytest.mark.asyncio
async def test_mcp_mode_reuses_reachable_brain(monkeypatch: pytest.MonkeyPatch) -> None:
    """MCP mode records a borrower lease when the shared Brain is reused."""
    from types import SimpleNamespace

    from contextunity.cli.local import mcp_supervisor

    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.grpc_servers = []
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            brain_url="localhost:50051",
            forge=SimpleNamespace(
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-test"),
            ),
        ),
    )
    lease = SimpleNamespace(started=False)
    monkeypatch.setattr(
        mcp_supervisor,
        "acquire_brain_lease",
        lambda _endpoint, *, runtime_dir: lease if runtime_dir == Path("/runtime/contextunity-test") else None,
    )

    assert await supervisor.ensure_mcp_brain() is False
    assert supervisor.mcp_brain_lease is lease
    assert supervisor.grpc_servers == []


@pytest.mark.asyncio
async def test_mcp_mode_starts_brain_embedding_and_forge_lifecycle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor._shutdown_started = False
    started: list[str] = []

    mcp_options: dict[str, object] = {}

    async def fake_shutdown() -> None:
        return None

    async def fake_ensure_brain() -> bool:
        started.append("brain")
        supervisor.mcp_brain_lease = SimpleNamespace(
            lease_id="writer-lease",
            write_enabled=True,
            release=lambda: None,
        )
        return True

    async def fake_embedding_loop(
        *,
        brain_url: str | None = None,
        on_ready: object = None,
        write_contract_context: object = None,
    ) -> None:
        assert brain_url == "127.0.0.1:50151"
        assert getattr(write_contract_context, "lease_id", None) == "writer-lease"
        started.append("embeddings")
        assert callable(on_ready)
        on_ready()
        await asyncio.Event().wait()

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=True,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )

    def start_forge_mcp(**kwargs: object) -> None:
        mcp_options.update(kwargs)
        started.append("forge-mcp")

    monkeypatch.setattr(supervisor, "start_forge_mcp", start_forge_mcp)
    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.run_doc_embedding_loop",
        fake_embedding_loop,
    )
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)

    task = asyncio.create_task(supervisor.run_mcp_forever())
    await asyncio.sleep(0)
    supervisor.shutdown_event.set()
    await task

    assert started == ["brain", "embeddings", "forge-mcp"]
    assert mcp_options["write_enabled"] is True
    assert getattr(mcp_options["write_contract_context"], "lease_id") == "writer-lease"


@pytest.mark.asyncio
async def test_mcp_mode_respects_disabled_doc_embeddings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The configured embedding gate must control the HTTP MCP lifecycle."""
    from types import SimpleNamespace

    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor._shutdown_started = False
    started: list[str] = []

    async def fake_shutdown() -> None:
        return None

    async def fake_ensure_brain() -> bool:
        started.append("brain")
        supervisor.mcp_brain_lease = SimpleNamespace(
            lease_id="read-only-lease",
            write_enabled=False,
            release=lambda: None,
        )
        return True

    async def forbidden_embedding_loop(**_kwargs: object) -> None:
        raise AssertionError("embedding loop must remain gated off")

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=False,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )
    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(
        supervisor,
        "start_forge_mcp",
        lambda **_kwargs: started.append("forge-mcp"),
    )
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.run_doc_embedding_loop",
        forbidden_embedding_loop,
    )
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)

    task = asyncio.create_task(supervisor.run_mcp_forever())
    await asyncio.sleep(0)
    supervisor.shutdown_event.set()
    await task

    assert started == ["brain", "forge-mcp"]


@pytest.mark.asyncio
async def test_mcp_mode_propagates_embedding_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed required embedding consumer must stop the MCP runtime."""
    from types import SimpleNamespace

    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor._shutdown_started = False
    shutdown_called = False

    async def fake_shutdown() -> None:
        nonlocal shutdown_called
        shutdown_called = True

    async def fake_ensure_brain() -> bool:
        supervisor.mcp_brain_lease = SimpleNamespace(
            lease_id="writer-lease",
            write_enabled=True,
            release=lambda: None,
        )
        return True

    async def failed_embedding_loop(**_kwargs: object) -> None:
        raise RuntimeError("embedding consumer failed")

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=True,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )
    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(supervisor, "start_forge_mcp", lambda **_kwargs: None)
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.run_doc_embedding_loop",
        failed_embedding_loop,
    )
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)

    with pytest.raises(RuntimeError, match="embedding consumer failed"):
        await asyncio.wait_for(supervisor.run_mcp_forever(), timeout=0.2)

    assert shutdown_called is True


@pytest.mark.asyncio
async def test_mcp_lifecycle_settles_readiness_observer_after_pre_ready_embedding_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pre-ready embedding failure must not leave its readiness observer pending."""
    from contextunity.cli.local import mcp_supervisor

    shutdown_called = False
    created_tasks: list[asyncio.Task[None]] = []
    original_create_task = asyncio.create_task

    async def ensure_mcp_brain() -> bool:
        return True

    async def shutdown() -> None:
        nonlocal shutdown_called
        shutdown_called = True

    async def failed_embedding_loop(**_kwargs: object) -> None:
        raise RuntimeError("embedding consumer failed before readiness")

    def start_forge_mcp(**_kwargs: object) -> None:
        pytest.fail("Forge MCP must not start before readiness")

    def record_create_task(
        coroutine: Coroutine[Any, Any, None],
        *,
        name: str | None = None,
        context: contextvars.Context | None = None,
    ) -> asyncio.Task[None]:
        task = original_create_task(coroutine, name=name, context=context)
        created_tasks.append(task)
        return task

    owner = cast(
        mcp_supervisor.McpRuntimeOwner,
        SimpleNamespace(
            dev_mode=False,
            shutdown_event=asyncio.Event(),
            subprocesses={},
            reader_tasks={},
            mcp_brain_lease=SimpleNamespace(
                lease_id="writer-lease",
                write_enabled=True,
                release=lambda: None,
            ),
            ensure_mcp_brain=ensure_mcp_brain,
            start_forge_mcp=start_forge_mcp,
            shutdown=shutdown,
        ),
    )
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=True,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.run_doc_embedding_loop",
        failed_embedding_loop,
    )
    monkeypatch.setattr(mcp_supervisor.asyncio, "create_task", record_create_task)

    loop = asyncio.get_running_loop()
    unhandled: list[dict[str, object]] = []
    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, context: unhandled.append(context))
    try:
        with pytest.raises(RuntimeError, match="embedding consumer failed before readiness"):
            await mcp_supervisor.run_mcp_lifecycle(owner)
        gc.collect()
        await asyncio.sleep(0)
    finally:
        loop.set_exception_handler(previous_handler)

    assert shutdown_called is True
    assert len(created_tasks) == 2
    ready_task = created_tasks[1]
    assert ready_task.done()
    assert ready_task.cancelled()
    assert unhandled == []


async def _async_false() -> bool:
    return False


@pytest.mark.parametrize("child_name", ["forge-mcp", "forge-jobs-worker"])
@pytest.mark.asyncio
async def test_mcp_child_exit_releases_brain_lease_and_shutdowns(
    monkeypatch: pytest.MonkeyPatch,
    child_name: str,
) -> None:
    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor.subprocesses = {}
    supervisor.reader_tasks = {}
    supervisor.mcp_brain_lease = None
    released = asyncio.Event()
    shutdown_called = asyncio.Event()

    async def fake_ensure_brain() -> bool:
        supervisor.mcp_brain_lease = SimpleNamespace(
            lease_id="writer-lease",
            write_enabled=True,
            release=released.set,
        )
        return True

    def fake_start_forge_mcp(**_kwargs: object) -> None:
        supervisor.subprocesses[child_name] = SimpleNamespace(poll=lambda: 1)

    async def fake_shutdown() -> None:
        shutdown_called.set()

    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(supervisor, "start_forge_mcp", fake_start_forge_mcp)
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=False,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )

    with pytest.raises(RuntimeError, match=child_name):
        await asyncio.wait_for(supervisor.run_mcp_forever(), timeout=1)

    assert released.is_set()
    assert shutdown_called.is_set()


@pytest.mark.asyncio
async def test_mcp_release_failure_still_shutdowns_owned_children(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor.subprocesses = {}
    supervisor.reader_tasks = {}
    supervisor.mcp_brain_lease = None
    shutdown_called = asyncio.Event()

    def fail_release() -> None:
        raise RuntimeError("lease release failed")

    async def fake_ensure_brain() -> bool:
        supervisor.mcp_brain_lease = SimpleNamespace(
            lease_id="writer-lease",
            write_enabled=True,
            release=fail_release,
        )
        return True

    def fake_start_forge_mcp(**_kwargs: object) -> None:
        supervisor.shutdown_event.set()

    async def fake_shutdown() -> None:
        shutdown_called.set()

    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(supervisor, "start_forge_mcp", fake_start_forge_mcp)
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=False,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )

    with pytest.raises(RuntimeError, match="lease release failed"):
        await supervisor.run_mcp_forever()

    assert supervisor.mcp_brain_lease is not None
    assert shutdown_called.is_set()


@pytest.mark.asyncio
async def test_mcp_operator_shutdown_preserves_simultaneous_child_exit() -> None:
    from contextunity.cli.local.mcp_supervisor import _wait_for_shutdown_or_embedding_failure

    owner = SimpleNamespace(
        shutdown_event=asyncio.Event(),
        subprocesses={"forge-mcp": SimpleNamespace(poll=lambda: 1)},
    )
    owner.shutdown_event.set()
    loop = asyncio.get_running_loop()
    unhandled: list[dict[str, object]] = []
    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, context: unhandled.append(context))
    try:
        with pytest.raises(RuntimeError, match="forge-mcp"):
            await _wait_for_shutdown_or_embedding_failure(owner, None)
        gc.collect()
        await asyncio.sleep(0)
    finally:
        loop.set_exception_handler(previous_handler)

    assert unhandled == []


@pytest.mark.asyncio
async def test_mcp_shutdown_boundary_rechecks_child_after_observer_poll() -> None:
    from contextunity.cli.local.mcp_supervisor import _wait_for_shutdown_or_embedding_failure

    first_poll = asyncio.Event()
    failed = False

    def poll() -> int | None:
        first_poll.set()
        return 1 if failed else None

    owner = SimpleNamespace(
        shutdown_event=asyncio.Event(),
        subprocesses={"forge-jobs-worker": SimpleNamespace(poll=poll)},
    )
    wait_task = asyncio.create_task(_wait_for_shutdown_or_embedding_failure(owner, None))
    await first_poll.wait()
    failed = True
    owner.shutdown_event.set()

    with pytest.raises(RuntimeError, match="forge-jobs-worker"):
        await wait_task


@pytest.mark.asyncio
async def test_mcp_cleanup_releases_lease_after_non_writer_shutdown_failure() -> None:
    from contextunity.cli.local.mcp_supervisor import _cleanup_mcp_lifecycle

    released = False

    def release() -> None:
        nonlocal released
        released = True

    async def shutdown() -> None:
        raise RuntimeError("reader cleanup failed")

    owner = SimpleNamespace(
        mcp_brain_lease=SimpleNamespace(release=release),
        subprocesses={"forge-mcp": SimpleNamespace(poll=lambda: 0)},
        shutdown=shutdown,
    )

    errors = await _cleanup_mcp_lifecycle(owner, None)

    assert [str(error) for error in errors] == ["reader cleanup failed"]
    assert released is True
    assert owner.mcp_brain_lease is None


@pytest.mark.asyncio
async def test_cancelled_brain_acquisition_reclaims_lease_exactly_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_supervisor

    started = threading.Event()
    proceed = threading.Event()
    releases = 0

    class Lease:
        def release(self) -> None:
            nonlocal releases
            releases += 1

    def acquire(*_args: object, **_kwargs: object) -> Lease:
        started.set()
        assert proceed.wait(timeout=2)
        return Lease()

    owner = SimpleNamespace(mcp_brain_lease=None)
    monkeypatch.setattr(mcp_supervisor, "acquire_brain_lease", acquire)
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(mcp_brain_runtime_dir=Path("/runtime/test"), mcp_brain_port=50151)
        ),
    )

    task = asyncio.create_task(mcp_supervisor.ensure_mcp_brain(owner))
    assert await asyncio.to_thread(started.wait, 1)
    task.cancel()
    task.cancel()
    proceed.set()

    with pytest.raises(asyncio.CancelledError):
        await task

    assert releases == 1
    assert owner.mcp_brain_lease is None


@pytest.mark.asyncio
async def test_mcp_brain_exit_fails_lifecycle() -> None:
    from contextunity.cli.local.mcp_supervisor import _wait_for_shutdown_or_embedding_failure

    owner = SimpleNamespace(
        shutdown_event=asyncio.Event(),
        subprocesses={},
        mcp_brain_lease=SimpleNamespace(runtime_alive=lambda: False),
    )

    with pytest.raises(RuntimeError, match="Brain process exited"):
        await asyncio.wait_for(_wait_for_shutdown_or_embedding_failure(owner, None), timeout=1)


@pytest.mark.asyncio
async def test_shutdown_attempts_every_process_and_preserves_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor._shutdown_started = False
    supervisor.subprocesses = {
        "first": SimpleNamespace(poll=lambda: None),
        "second": SimpleNamespace(poll=lambda: 0),
    }
    supervisor.reader_tasks = {}
    supervisor.grpc_servers = []
    attempted: list[str] = []

    def terminate(name: str, _proc: object) -> None:
        attempted.append(name)
        if name == "first":
            raise RuntimeError("first remained alive")

    monkeypatch.setattr(supervisor, "_terminate_process", terminate)

    with pytest.raises(BaseExceptionGroup, match="Local supervisor shutdown failed"):
        await supervisor.shutdown()

    assert attempted == ["first", "second"]
    assert tuple(supervisor.subprocesses) == ("first",)
    assert supervisor._shutdown_started is False


@pytest.mark.asyncio
async def test_cancelled_brain_acquisition_preserves_release_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_supervisor

    started = threading.Event()
    proceed = threading.Event()

    class Lease:
        def release(self) -> None:
            raise RuntimeError("cancelled lease release failed")

    def acquire(*_args: object, **_kwargs: object) -> Lease:
        started.set()
        assert proceed.wait(timeout=2)
        return Lease()

    owner = SimpleNamespace(mcp_brain_lease=None)
    monkeypatch.setattr(mcp_supervisor, "acquire_brain_lease", acquire)
    monkeypatch.setattr(mcp_supervisor, "local_mcp_brain_url", lambda: "127.0.0.1:50151", raising=False)
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(mcp_brain_runtime_dir=Path("/runtime/test"), mcp_brain_port=50151)
        ),
    )

    task = asyncio.create_task(mcp_supervisor.ensure_mcp_brain(owner))
    assert await asyncio.to_thread(started.wait, 1)
    task.cancel()
    proceed.set()

    with pytest.raises(BaseExceptionGroup) as caught:
        await task

    assert any(isinstance(error, asyncio.CancelledError) for error in caught.value.exceptions)
    assert any(str(error) == "cancelled lease release failed" for error in caught.value.exceptions)
    assert owner.mcp_brain_lease is None


def test_terminate_process_escalates_and_reaps_signal_resistant_group() -> None:
    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    proc = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import signal,time;"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN);"
                "print('ready', flush=True);"
                "time.sleep(30)"
            ),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    try:
        assert proc.stdout is not None
        assert proc.stdout.readline().strip() == b"ready"
        supervisor._terminate_process("signal-resistant", proc)
        assert proc.poll() is not None
    finally:
        if proc.poll() is None:
            proc.kill()
            _ = proc.wait(timeout=2)
