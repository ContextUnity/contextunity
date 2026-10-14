"""Cross-process executor election through the public SDK bootstrap entrypoint."""

from __future__ import annotations

import multiprocessing
import os
import signal
from dataclasses import dataclass
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from pathlib import Path
from queue import Empty
from typing import Protocol

import pytest

pytestmark = pytest.mark.integration


@dataclass(frozen=True)
class _WorkerResult:
    kind: str
    project_id: str
    owns_lease: bool | None = None
    process_id: int | None = None
    child_pid: int | None = None
    detail: str | None = None


@dataclass(frozen=True)
class _ForkMessage:
    kind: str
    process_id: int


class _Event(Protocol):
    def set(self) -> None: ...

    def wait(self, timeout: float | None = None) -> bool: ...


class _ResultQueue(Protocol):
    def get(self, block: bool = True, timeout: float | None = None) -> object: ...

    def put(self, obj: object) -> None: ...


def _write_manifest(path: Path, project_id: str) -> None:
    path.write_text(
        f"""\
apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: {project_id}
  name: Election test
services:
  router:
    enabled: true
  brain:
    enabled: false
  worker:
    enabled: false
  shield:
    enabled: false
router:
  default_graph: main
  graph:
    main:
      id: {project_id}
      template: yaml:retrieval_augmented
      config_ref: router/retry.yaml
  config:
    allowed_tools: []
    models_ref: router/models.yaml
    prompts_ref: router/prompts/
observability:
  health_probe: true
  readiness_check_mode: stream
  expected_tools: []
  tracing:
    transport: disabled
""",
        encoding="utf-8",
    )


def _register_worker(
    runtime_dir: str,
    project_id: str,
    manifest_path: str,
    start_event: _Event,
    release_event: _Event,
    result_queue: _ResultQueue,
    fork_connection: Connection | None = None,
    hold_until_terminated: bool = False,
) -> None:
    os.environ["CU_SDK_RUNTIME_DIR"] = runtime_dir
    os.environ["CU_PLATFORM_SECRET"] = "executor-election-test-secret"

    from contextunity.core.config import reset_core_config

    reset_core_config()

    from collections.abc import Callable, Coroutine

    from contextunity.core.sdk.bootstrap.api import register_and_start
    from contextunity.core.sdk.client import ExecutorLease
    from contextunity.core.sdk.clients.router.async_client import RouterClient
    from contextunity.core.sdk.config import ProjectBootstrapConfig
    from contextunity.core.sdk.streaming.bidi import StreamLoopControl

    class RecordingRuntime:
        lease: ExecutorLease | None = None

        def initialize(self) -> None:
            return None

        def start_bootstrap(
            self,
            bootstrap_factory: Callable[[RouterClient], Coroutine[object, object, None]],
            *,
            control: StreamLoopControl,
            lease: ExecutorLease,
        ) -> None:
            del bootstrap_factory, control
            self.lease = lease

    if not start_event.wait(20):
        raise TimeoutError("process start barrier timed out")

    runtime = RecordingRuntime()
    try:
        register_and_start(
            config=ProjectBootstrapConfig(
                project_id=project_id,
                manifest_path=manifest_path,
                router_url="dns:///router",
            ),
            background=False,
            start_executor=False,
            graceful_fallback=False,
            project_runtime=runtime,
        )
    except BaseException as exc:
        result_queue.put(_WorkerResult("error", project_id, process_id=os.getpid(), detail=repr(exc)))
        raise

    child_pid: int | None = None
    lease = runtime.lease
    if lease is not None and fork_connection is not None:
        child_pid = os.fork()
        if child_pid == 0:
            try:
                lease.release()
                fork_connection.send(_ForkMessage("fork-child-alive", os.getpid()))
                _ = fork_connection.recv()
                fork_connection.send(_ForkMessage("fork-child-exited", os.getpid()))
            finally:
                os._exit(0)
        fork_connection.close()

    result_queue.put(_WorkerResult("ready", project_id, lease is not None, os.getpid(), child_pid))
    if lease is not None:
        if hold_until_terminated:
            while True:
                signal.pause()
        if not release_event.wait(30):
            raise TimeoutError("lease release barrier timed out")
        lease.release()
        result_queue.put(_WorkerResult("released", project_id, process_id=os.getpid()))


def _start_worker(
    *,
    runtime_dir: Path,
    project_id: str,
    manifest_path: Path,
    start_event: _Event,
    release_event: _Event,
    result_queue: _ResultQueue,
    fork_connection: Connection | None = None,
    hold_until_terminated: bool = False,
) -> BaseProcess:
    process = multiprocessing.Process(
        target=_register_worker,
        args=(
            str(runtime_dir),
            project_id,
            str(manifest_path),
            start_event,
            release_event,
            result_queue,
            fork_connection,
            hold_until_terminated,
        ),
    )
    process.start()
    return process


def _ready(result_queue: _ResultQueue, count: int) -> list[_WorkerResult]:
    results: list[_WorkerResult] = []
    for _ in range(count):
        try:
            item = result_queue.get(timeout=20)
        except Empty as exc:
            raise AssertionError("timed out waiting for process election results") from exc
        assert isinstance(item, _WorkerResult)
        assert item.kind != "error", item
        assert item.kind == "ready", item
        results.append(item)
    return results


def _join_workers(workers: list[BaseProcess]) -> None:
    for process in workers:
        process.join(timeout=10)
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)
        assert not process.is_alive()
        assert process.exitcode == 0


def test_register_and_start_elects_one_process_per_project_and_reacquires_after_release(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    context = multiprocessing.get_context()
    runtime_dir = (tmp_path / "runtime").resolve()
    monkeypatch.setenv("CU_SDK_RUNTIME_DIR", str(runtime_dir))
    from contextunity.core.config import reset_core_config

    reset_core_config()
    shared_manifest = tmp_path / "shared-project.yaml"
    other_manifest = tmp_path / "other-project.yaml"
    _write_manifest(shared_manifest, "shared-project")
    _write_manifest(other_manifest, "other-project")

    start_event = context.Event()
    release_event = context.Event()
    result_queue = context.Queue()
    workers = [
        _start_worker(
            runtime_dir=runtime_dir,
            project_id="shared-project",
            manifest_path=shared_manifest,
            start_event=start_event,
            release_event=release_event,
            result_queue=result_queue,
        ),
        _start_worker(
            runtime_dir=runtime_dir,
            project_id="shared-project",
            manifest_path=shared_manifest,
            start_event=start_event,
            release_event=release_event,
            result_queue=result_queue,
        ),
        _start_worker(
            runtime_dir=runtime_dir,
            project_id="other-project",
            manifest_path=other_manifest,
            start_event=start_event,
            release_event=release_event,
            result_queue=result_queue,
        ),
    ]
    try:
        start_event.set()
        results = _ready(result_queue, 3)
        owners = [item for item in results if item.owns_lease is True]
        assert sum(item.project_id == "shared-project" for item in owners) == 1
        assert sum(item.project_id == "other-project" for item in owners) == 1

        lock_paths = tuple(runtime_dir.iterdir())
        assert lock_paths
        assert all(path.resolve().is_relative_to(runtime_dir) for path in lock_paths)

        release_event.set()
        for _ in owners:
            released = result_queue.get(timeout=10)
            assert isinstance(released, _WorkerResult)
            assert released.kind == "released"
        _join_workers(workers)

        retry_start = context.Event()
        retry_release = context.Event()
        retry_start.set()
        retry_release.set()
        retry_worker = _start_worker(
            runtime_dir=runtime_dir,
            project_id="shared-project",
            manifest_path=shared_manifest,
            start_event=retry_start,
            release_event=retry_release,
            result_queue=result_queue,
        )
        retry = _ready(result_queue, 1)[0]
        assert retry.owns_lease is True
        released = result_queue.get(timeout=10)
        assert isinstance(released, _WorkerResult)
        assert released.kind == "released"
        _join_workers([retry_worker])
    finally:
        release_event.set()
        _join_workers(workers)
        reset_core_config()


def test_fork_child_cannot_unlock_or_pin_parent_lease_after_owner_death(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    context = multiprocessing.get_context()
    runtime_dir = (tmp_path / "runtime").resolve()
    monkeypatch.setenv("CU_SDK_RUNTIME_DIR", str(runtime_dir))
    from contextunity.core.config import reset_core_config

    reset_core_config()
    manifest = tmp_path / "fork-project.yaml"
    _write_manifest(manifest, "fork-project")
    start_event = context.Event()
    release_event = context.Event()
    result_queue = context.Queue()
    parent_connection, child_connection = context.Pipe(duplex=True)
    owner = _start_worker(
        runtime_dir=runtime_dir,
        project_id="fork-project",
        manifest_path=manifest,
        start_event=start_event,
        release_event=release_event,
        result_queue=result_queue,
        fork_connection=child_connection,
        hold_until_terminated=True,
    )
    contender: BaseProcess | None = None
    successor: BaseProcess | None = None
    child_pid: int | None = None
    child_acknowledged_exit = False
    try:
        start_event.set()
        owner_result = _ready(result_queue, 1)[0]
        assert owner_result.owns_lease is True
        assert parent_connection.poll(20)
        child_message: object = parent_connection.recv()
        assert isinstance(child_message, _ForkMessage)
        assert child_message.kind == "fork-child-alive"
        child_pid = child_message.process_id

        blocked_start = context.Event()
        blocked_start.set()
        blocked_release = context.Event()
        blocked_release.set()
        contender = _start_worker(
            runtime_dir=runtime_dir,
            project_id="fork-project",
            manifest_path=manifest,
            start_event=blocked_start,
            release_event=blocked_release,
            result_queue=result_queue,
        )
        blocked = _ready(result_queue, 1)[0]
        assert blocked.owns_lease is False
        _join_workers([contender])

        owner.terminate()
        owner.join(timeout=10)
        assert not owner.is_alive()

        successor_start = context.Event()
        successor_start.set()
        successor_release = context.Event()
        successor_release.set()
        successor = _start_worker(
            runtime_dir=runtime_dir,
            project_id="fork-project",
            manifest_path=manifest,
            start_event=successor_start,
            release_event=successor_release,
            result_queue=result_queue,
        )
        successor_result = _ready(result_queue, 1)[0]
        assert successor_result.owns_lease is True
        released = result_queue.get(timeout=10)
        assert isinstance(released, _WorkerResult)
        assert released.kind == "released"
        _join_workers([successor])
    finally:
        try:
            parent_connection.send(_ForkMessage("stop", os.getpid()))
            if parent_connection.poll(5):
                exited: object = parent_connection.recv()
                assert isinstance(exited, _ForkMessage)
                assert exited.kind == "fork-child-exited"
                child_acknowledged_exit = True
        except (BrokenPipeError, EOFError, OSError):
            pass
        if child_pid is not None and not child_acknowledged_exit:
            try:
                os.kill(child_pid, 15)
            except ProcessLookupError:
                pass
        parent_connection.close()
        child_connection.close()
        release_event.set()
        for process in (owner, contender, successor):
            if process is not None:
                process.join(timeout=5)
                if process.is_alive():
                    process.terminate()
                    process.join(timeout=5)
        reset_core_config()
