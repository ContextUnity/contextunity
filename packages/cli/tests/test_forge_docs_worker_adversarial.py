"""Adversarial contracts for Forge docs-worker ownership (strict-typed).

Evidence: enabled HTTP MCP callers spawn worker before MCP (disabled spawns
neither); LocalSupervisor reload uses exact worker command/env and forge-stack
restart includes worker when present; stdio missing bearer fails before
ownership and success path cleanup order; process-group TERM/race/KILL/final-
timeout is bounded and non-raising.
"""

from __future__ import annotations

import asyncio
import signal
import subprocess
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn

import pytest
from contextunity.core.exceptions import ConfigurationError

StreamFn = Callable[[str, subprocess.Popen[bytes]], Awaitable[None]]
WaitOutcome = int | type[BaseException]


@dataclass(slots=True)
class _FakeProcess:
    pid: int = 1000
    exit_code: int | None = None
    wait_timeouts: list[float | None] = field(default_factory=list)
    wait_behavior: list[WaitOutcome] = field(default_factory=list)
    _i: int = 0

    def poll(self) -> int | None:
        return self.exit_code

    def wait(self, timeout: float | None = None) -> int:
        self.wait_timeouts.append(timeout)
        if self._i < len(self.wait_behavior):
            outcome = self.wait_behavior[self._i]
            self._i += 1
            if isinstance(outcome, type) and issubclass(outcome, BaseException):
                if issubclass(outcome, subprocess.TimeoutExpired):
                    raise subprocess.TimeoutExpired("forge docs worker", timeout if timeout is not None else 0.0)
                raise outcome()
            self.exit_code = outcome
            return outcome
        if self.exit_code is not None:
            return self.exit_code
        self.exit_code = 0
        return 0


@dataclass(slots=True)
class _SpawnTracker:
    records: list[tuple[str, list[str], str | None]] = field(default_factory=list)

    def spawn(
        self,
        *,
        name: str,
        cmd: list[str],
        cwd: str | None,
        env: dict[str, str],
        subprocesses: dict[str, subprocess.Popen[bytes]],
        reader_tasks: dict[str, asyncio.Task[None]],
        stream_output_fn: StreamFn,
    ) -> None:
        _ = env, subprocesses, reader_tasks, stream_output_fn
        self.records.append((name, list(cmd), cwd))


async def _noop(_n: str, _p: subprocess.Popen[bytes]) -> None:
    return None


def _cfg() -> SimpleNamespace:
    return SimpleNamespace(forge=SimpleNamespace(mcp_port=8301))


def _env() -> dict[str, str]:
    return {
        "CU_FORGE_MCP_BEARER": "operator-token",
        "CU_FORGE_BOOTSTRAP_BEARER": "operator-token",
        "FORGE_DOCS_SERVICE_BEARER": "service-token",
        "MCP_PORT": "8301",
        "CU_EMBEDDED": "0",
    }


def _dead() -> subprocess.Popen[bytes]:
    p = subprocess.Popen(["true"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _ = p.wait(timeout=5)
    return p


def _patch_spawn(mp: pytest.MonkeyPatch, t: _SpawnTracker) -> None:
    from contextunity.cli.local import forge

    mp.setattr("contextunity.cli.config.get_cli_config", _cfg)
    mp.setattr(forge, "_build_forge_env", lambda **_: _env())
    mp.setattr(forge, "_spawn_forge_subprocess", t.spawn)
    mp.setattr(forge, "build_service_command", lambda _n: (["forge-mcp"], None))


@pytest.mark.parametrize("caller", ["service", "mcp_supervisor"])
def test_enabled_http_mcp_callers_spawn_worker_before_mcp(
    monkeypatch: pytest.MonkeyPatch, caller: str
) -> None:
    from contextunity.cli.local import forge, mcp_supervisor

    t = _SpawnTracker()
    _patch_spawn(monkeypatch, t)
    if caller == "mcp_supervisor":
        monkeypatch.setattr(mcp_supervisor, "is_forge_available", lambda: True)
        monkeypatch.setattr(mcp_supervisor, "build_mcp_runtime_env_overrides", lambda: {})
        mcp_supervisor.start_forge_mcp(
            SimpleNamespace(subprocesses={}, reader_tasks={}, stream_output=_noop),
            mode="embedded",
        )
    else:
        forge.start_forge_mcp_service(
            mode="embedded",
            env_overrides={},
            subprocesses={},
            reader_tasks={},
            stream_output_fn=_noop,
        )
    assert [r[0] for r in t.records] == [forge.FORGE_JOBS_WORKER_NAME, "forge-mcp"]
    assert t.records[0][1] == list(forge.FORGE_JOBS_WORKER_COMMAND)
    assert t.records[0][2] is None


def test_local_supervisor_never_starts_mcp(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.cli.local.supervisor import LocalSupervisor

    monkeypatch.setattr("contextunity.cli.local.supervisor.is_forge_available", lambda: True)
    monkeypatch.setattr("contextunity.cli.local.supervisor.start_forge_service", lambda **_: None)
    monkeypatch.setattr("contextunity.cli.local.supervisor.build_runtime_env_overrides", lambda: {})
    s = LocalSupervisor.__new__(LocalSupervisor)
    s.subprocesses = {}
    s.reader_tasks = {}
    s._start_forge(mode="subprocess")
    assert s.subprocesses == {}


@pytest.mark.asyncio
async def test_reload_uses_exact_worker_command_and_forge_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local.forge import FORGE_JOBS_WORKER_COMMAND, FORGE_JOBS_WORKER_NAME
    from contextunity.cli.local.supervisor import LocalSupervisor

    expected = {"CU_FORGE_MCP_BEARER": "reload-token", "CU_EMBEDDED": "0", "MCP_PORT": "8301"}
    got_cmd: list[str] = []
    got_cwd: str | None = "unset"
    got_env: dict[str, str] | None = None
    restarted = _dead()

    def fake_popen(
        cmd: list[str], cwd: str | None = None, env: dict[str, str] | None = None, **_k: object
    ) -> subprocess.Popen[bytes]:
        nonlocal got_cwd, got_env
        got_cmd[:] = list(cmd)
        got_cwd, got_env = cwd, (dict(env) if env is not None else None)
        return restarted

    monkeypatch.setattr("contextunity.cli.local.forge.build_forge_subprocess_env", lambda **_: dict(expected))
    monkeypatch.setattr("contextunity.cli.local.supervisor.subprocess.Popen", fake_popen)
    monkeypatch.setattr("contextunity.cli.local.supervisor.time.sleep", lambda _: None)
    s = LocalSupervisor.__new__(LocalSupervisor)
    s.subprocesses = {FORGE_JOBS_WORKER_NAME: _dead()}
    s.reader_tasks = {}
    monkeypatch.setattr(s, "stream_output", _noop)
    s._restart_service(FORGE_JOBS_WORKER_NAME)
    assert got_cmd == list(FORGE_JOBS_WORKER_COMMAND)
    assert got_cwd is None and got_env == expected
    assert s.subprocesses[FORGE_JOBS_WORKER_NAME] is restarted


@pytest.mark.parametrize(
    ("changed", "with_worker", "expected"),
    [
        ("forge", True, ("forge", "worker", "forge-mcp")),
        ("forge-mcp", True, ("forge", "worker", "forge-mcp")),
        ("forge", False, ("forge", "forge-mcp")),
    ],
    ids=["forge+worker", "mcp+worker", "forge-no-worker"],
)
def test_forge_stack_restart_includes_worker_when_present(
    monkeypatch: pytest.MonkeyPatch, changed: str, with_worker: bool, expected: tuple[str, ...]
) -> None:
    from contextunity.cli.local.forge import FORGE_JOBS_WORKER_NAME
    from contextunity.cli.local.supervisor import LocalSupervisor

    restarts: list[str] = []
    procs: dict[str, subprocess.Popen[bytes]] = {"forge": _dead(), "forge-mcp": _dead()}
    if with_worker:
        procs[FORGE_JOBS_WORKER_NAME] = _dead()
    s = LocalSupervisor.__new__(LocalSupervisor)
    s.subprocesses, s.reader_tasks = procs, {}
    monkeypatch.setattr(s, "_restart_service", restarts.append)
    s._on_file_change(changed)
    assert tuple("worker" if n == FORGE_JOBS_WORKER_NAME else n for n in restarts) == expected


def _patch_stdio(mp: pytest.MonkeyPatch) -> None:
    from contextunity.cli.local import mcp
    from contextunity.worker import config as worker_config

    mp.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=True,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-adversarial"),
            )
        ),
    )
    mp.setattr("contextunity.cli.local.runtime_env.local_mcp_brain_url", lambda: "127.0.0.1:50151")
    mp.setattr(worker_config, "reset_config", lambda: None)
    mp.setattr(mcp, "build_service_command", lambda _n: (["forge-mcp"], None))


def test_stdio_missing_bearer_fails_before_resource_ownership(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    events: list[str] = []
    _patch_stdio(monkeypatch)

    def forbid(*_a: object, **_k: object) -> None:
        events.append("owned")
        raise AssertionError("ownership before bearer gate")

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", forbid)
    monkeypatch.setattr("contextunity.cli.local.doc_embeddings.start_doc_embedding_thread", forbid)
    monkeypatch.setattr(mcp, "build_forge_subprocess_env", lambda **_: {})
    monkeypatch.setattr(mcp, "_start_docs_worker", forbid)
    monkeypatch.setattr(mcp, "_run_forge_with_supervision", forbid)
    with pytest.raises(ConfigurationError, match="operator credentials"):
        _ = mcp._run_local_mcp_stdio()
    assert events == []


def test_stdio_success_releases_owned_resources_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime
    from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext

    events: list[str] = []
    _patch_stdio(monkeypatch)

    class _Lease:
        lease_id = "active-lease"
        write_enabled = True

        def release(self) -> None:
            events.append("brain_release")

    class _Emb:
        def stop(self) -> None:
            events.append("embedding_stop")

    def acquire(endpoint: str, *, runtime_dir: Path) -> _Lease:
        assert endpoint == "127.0.0.1:50151"
        assert runtime_dir == Path("/runtime/contextunity-adversarial")
        events.append("brain_acquire")
        return _Lease()

    def emb(
        *,
        brain_url: str | None = None,
        write_contract_context: LocalMcpWriteContractContext | None = None,
    ) -> _Emb:
        assert brain_url == "127.0.0.1:50151"
        assert write_contract_context is not None
        assert write_contract_context.lease_id == "active-lease"
        events.append("embedding_start")
        return _Emb()

    def worker(_e: dict[str, str]) -> _FakeProcess:
        events.append("docs_worker_spawn")
        return _FakeProcess(pid=9, exit_code=None)

    def run(*_a: object, **_k: object) -> int:
        events.append("forge_spawn")
        return 0

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", acquire)
    monkeypatch.setattr("contextunity.cli.local.doc_embeddings.start_doc_embedding_thread", emb)
    monkeypatch.setattr(
        mcp,
        "build_forge_subprocess_env",
        lambda **_: {
            "CU_FORGE_MCP_BEARER": "t",
            "FORGE_DOCS_SERVICE_BEARER": "service-token",
        },
    )
    monkeypatch.setattr(mcp, "_start_docs_worker", worker)
    monkeypatch.setattr(mcp, "_terminate_docs_worker", lambda _w: events.append("docs_worker_stop"))
    monkeypatch.setattr(mcp, "_run_forge_with_supervision", run)
    assert mcp._run_local_mcp_stdio() == 0
    assert events == [
        "brain_acquire",
        "embedding_start",
        "docs_worker_spawn",
        "forge_spawn",
        "docs_worker_stop",
        "embedding_stop",
        "brain_release",
    ]


def test_stdio_mismatched_writer_starts_forge_for_reads_without_background_writers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    events: list[str] = []
    _patch_stdio(monkeypatch)

    class _Lease:
        lease_id = "read-only-lease"
        write_enabled = False

        def release(self) -> None:
            events.append("brain_release")

    def acquire(endpoint: str, *, runtime_dir: Path) -> _Lease:
        assert endpoint == "127.0.0.1:50151"
        assert runtime_dir == Path("/runtime/contextunity-adversarial")
        events.append("brain_acquire")
        return _Lease()

    def forge_run(*_args: object, **kwargs: object) -> int:
        environment = kwargs["env"]
        assert isinstance(environment, dict)
        assert environment["CU_FORGE_LOCAL_MCP_LEASE_ID"] == "read-only-lease"
        assert "CU_FORGE_LOCAL_MCP_RUNTIME_STATE" in environment
        assert environment["CU_FORGE_LOCAL_MCP_WRITE_ENABLED"] == "0"
        events.append("forge_spawn")
        return 0

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", acquire)
    monkeypatch.setattr(mcp, "build_forge_subprocess_env", lambda **_: {"CU_FORGE_MCP_BEARER": "t"})
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.start_doc_embedding_thread",
        lambda **_kwargs: pytest.fail("mismatched client must not start embeddings"),
    )
    monkeypatch.setattr(
        mcp,
        "_start_docs_worker",
        lambda _env: pytest.fail("mismatched client must not start a docs worker"),
    )
    monkeypatch.setattr(mcp, "_run_forge_with_supervision", forge_run)

    assert mcp._run_local_mcp_stdio() == 0
    assert events == ["brain_acquire", "forge_spawn", "brain_release"]


def test_stdio_lease_without_write_capability_starts_no_background_writers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    events: list[str] = []
    _patch_stdio(monkeypatch)

    class _Lease:
        lease_id = "unknown-capability-lease"

        def release(self) -> None:
            events.append("brain_release")

    def acquire(endpoint: str, *, runtime_dir: Path) -> _Lease:
        assert endpoint == "127.0.0.1:50151"
        assert runtime_dir == Path("/runtime/contextunity-adversarial")
        events.append("brain_acquire")
        return _Lease()

    def forge_run(*_args: object, **kwargs: object) -> int:
        environment = kwargs["env"]
        assert isinstance(environment, dict)
        assert environment["CU_FORGE_LOCAL_MCP_LEASE_ID"] == "unknown-capability-lease"
        events.append("forge_spawn")
        return 0

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", acquire)
    monkeypatch.setattr(mcp, "build_forge_subprocess_env", lambda **_: {"CU_FORGE_MCP_BEARER": "t"})
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.start_doc_embedding_thread",
        lambda **_kwargs: pytest.fail("unknown capability must not start embeddings"),
    )
    monkeypatch.setattr(
        mcp,
        "_start_docs_worker",
        lambda _env: pytest.fail("unknown capability must not start a docs worker"),
    )
    monkeypatch.setattr(mcp, "_run_forge_with_supervision", forge_run)

    assert mcp._run_local_mcp_stdio() == 0
    assert events == ["brain_acquire", "forge_spawn", "brain_release"]


@pytest.mark.parametrize(
    ("exit_code", "waits", "raise_on", "sigs", "timeouts"),
    [
        (0, (), frozenset(), (), ()),
        (None, (0,), frozenset(), ("SIGTERM",), (5,)),
        (None, (0,), frozenset({signal.SIGTERM}), ("SIGTERM",), (5,)),
        (None, (subprocess.TimeoutExpired, 0), frozenset(), ("SIGTERM", "SIGKILL"), (5, 2)),
        (None, (subprocess.TimeoutExpired, 0), frozenset({signal.SIGKILL}), ("SIGTERM", "SIGKILL"), (5, 2)),
        (
            None,
            (subprocess.TimeoutExpired, subprocess.TimeoutExpired),
            frozenset(),
            ("SIGTERM", "SIGKILL"),
            (5, 2),
        ),
    ],
    ids=["exited", "term-ok", "term-race", "escalate", "kill-race", "final-timeout"],
)
def test_terminate_docs_worker_process_group_is_bounded_and_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
    exit_code: int | None,
    waits: Sequence[WaitOutcome],
    raise_on: frozenset[signal.Signals],
    sigs: tuple[str, ...],
    timeouts: tuple[int, ...],
) -> None:
    from contextunity.cli.local import mcp

    events: list[str] = []

    def killpg(pid: int, sig: signal.Signals) -> None:
        events.append(f"killpg:{pid}:{sig.name}")
        if sig in raise_on:
            raise ProcessLookupError(pid)

    monkeypatch.setattr(mcp.os, "killpg", killpg)
    w = _FakeProcess(pid=42, exit_code=exit_code, wait_behavior=list(waits))
    if waits == (subprocess.TimeoutExpired, subprocess.TimeoutExpired):
        with pytest.raises(RuntimeError, match="still running"):
            mcp._terminate_docs_worker(w)
    else:
        mcp._terminate_docs_worker(w)
    assert events == [f"killpg:42:{s}" for s in sigs]
    assert w.wait_timeouts == list(timeouts)


def test_stdio_cleanup_attempts_all_owners_and_preserves_primary_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    _patch_stdio(monkeypatch)
    events: list[str] = []

    class Lease:
        lease_id = "active-lease"
        write_enabled = True

        def release(self) -> None:
            events.append("lease")
            raise RuntimeError("lease cleanup failed")

    class Embedding:
        def stop(self) -> None:
            events.append("embedding")
            raise RuntimeError("embedding cleanup failed")

        def is_alive(self) -> bool:
            return True

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", lambda *_args, **_kwargs: Lease())
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.start_doc_embedding_thread",
        lambda **_kwargs: Embedding(),
    )
    monkeypatch.setattr(
        mcp,
        "build_forge_subprocess_env",
        lambda **_: {"CU_FORGE_MCP_BEARER": "t", "FORGE_DOCS_SERVICE_BEARER": "service-token"},
    )
    monkeypatch.setattr(mcp, "_start_docs_worker", lambda _env: SimpleNamespace(poll=lambda: None))

    def terminate(_worker: object) -> None:
        events.append("worker")
        raise RuntimeError("worker cleanup failed")

    monkeypatch.setattr(mcp, "_terminate_docs_worker", terminate)
    monkeypatch.setattr(
        mcp,
        "_run_forge_with_supervision",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("forge failed")),
    )

    with pytest.raises(BaseExceptionGroup) as caught:
        _ = mcp._run_local_mcp_stdio()

    assert events == ["worker", "embedding"]
    assert {str(error) for error in caught.value.exceptions} == {
        "forge failed",
        "worker cleanup failed",
        "embedding cleanup failed",
        "Local MCP Brain lease retained while background writers remain active: docs worker, embedding thread",
    }


def test_stdio_releases_lease_after_failed_writer_result_is_stopped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    _patch_stdio(monkeypatch)
    released = False

    class Lease:
        lease_id = "active-lease"
        write_enabled = True

        def release(self) -> None:
            nonlocal released
            released = True

    class FailedEmbedding:
        def stop(self) -> None:
            raise RuntimeError("embedding writer failed")

        def is_alive(self) -> bool:
            return False

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", lambda *_args, **_kwargs: Lease())
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.start_doc_embedding_thread",
        lambda **_kwargs: FailedEmbedding(),
    )
    monkeypatch.setattr(
        mcp,
        "build_forge_subprocess_env",
        lambda **_: {"CU_FORGE_MCP_BEARER": "t", "FORGE_DOCS_SERVICE_BEARER": "service-token"},
    )
    monkeypatch.setattr(mcp, "_start_docs_worker", lambda _env: _FakeProcess(pid=7, exit_code=None))
    def fail_embedding(*_args: object, **_kwargs: object) -> NoReturn:
        raise mcp._MandatoryWriterExited(
            "embedding thread",
            "Local MCP document embedding consumer stopped unexpectedly",
        ) from RuntimeError("embedding writer failed")

    monkeypatch.setattr(mcp, "_run_forge_with_supervision", fail_embedding)

    with pytest.raises(RuntimeError, match="embedding consumer stopped unexpectedly") as caught:
        mcp._run_local_mcp_stdio()

    assert released is True
    assert caught.value.__cause__ is not None
    assert str(caught.value.__cause__) == "embedding writer failed"


def test_stdio_observes_dead_docs_worker_before_releasing_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    _patch_stdio(monkeypatch)
    released = False

    class Lease:
        lease_id = "active-lease"
        write_enabled = True

        def release(self) -> None:
            nonlocal released
            released = True

    class Embedding:
        def stop(self) -> None:
            return None

        def is_alive(self) -> bool:
            return False

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", lambda *_args, **_kwargs: Lease())
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.start_doc_embedding_thread",
        lambda **_kwargs: Embedding(),
    )
    monkeypatch.setattr(
        mcp,
        "build_forge_subprocess_env",
        lambda **_: {"CU_FORGE_MCP_BEARER": "t", "FORGE_DOCS_SERVICE_BEARER": "service-token"},
    )
    monkeypatch.setattr(mcp, "_start_docs_worker", lambda _env: _FakeProcess(pid=8, exit_code=17))
    def fail_worker(*_args: object, **_kwargs: object) -> NoReturn:
        raise mcp._MandatoryWriterExited(
            "docs worker",
            "Local MCP docs worker exited unexpectedly with status 17",
        )

    monkeypatch.setattr(mcp, "_run_forge_with_supervision", fail_worker)

    with pytest.raises(RuntimeError, match="docs worker exited unexpectedly with status 17"):
        mcp._run_local_mcp_stdio()

    assert released is True


@pytest.mark.parametrize("failed_owner", ["docs worker", "embedding thread"])
def test_forge_supervision_terminates_forge_when_mandatory_writer_exits(
    monkeypatch: pytest.MonkeyPatch,
    failed_owner: str,
) -> None:
    from contextunity.cli.local import mcp

    forge = _FakeProcess(pid=19, exit_code=None)
    terminated: list[tuple[object, str]] = []
    monkeypatch.setattr(mcp.subprocess, "Popen", lambda *_args, **_kwargs: forge)
    monkeypatch.setattr(
        mcp,
        "_terminate_owned_process",
        lambda process, *, owner: terminated.append((process, owner)),
    )
    docs_worker = _FakeProcess(pid=20, exit_code=17) if failed_owner == "docs worker" else None

    class FailedEmbedding:
        def is_alive(self) -> bool:
            return False

        def stop(self) -> None:
            raise RuntimeError("embedding writer failed")

    embedding = FailedEmbedding() if failed_owner == "embedding thread" else None

    with pytest.raises(mcp._MandatoryWriterExited, match="stopped|status 17"):
        mcp._run_forge_with_supervision(
            ["forge-mcp"],
            cwd=None,
            env={},
            docs_worker=docs_worker,
            embedding_thread=embedding,
        )

    assert terminated == [(forge, "Forge MCP")]


def test_forge_supervision_preserves_writer_and_termination_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp

    forge = _FakeProcess(pid=21, exit_code=None)
    monkeypatch.setattr(mcp.subprocess, "Popen", lambda *_args, **_kwargs: forge)
    monkeypatch.setattr(
        mcp,
        "_terminate_owned_process",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("Forge cleanup failed")),
    )

    with pytest.raises(BaseExceptionGroup) as caught:
        mcp._run_forge_with_supervision(
            ["forge-mcp"],
            cwd=None,
            env={},
            docs_worker=_FakeProcess(pid=22, exit_code=17),
            embedding_thread=None,
        )

    assert {str(error) for error in caught.value.exceptions} == {
        "Local MCP docs worker exited unexpectedly with status 17",
        "Forge cleanup failed",
    }


def test_stdio_termination_handler_remains_installed_during_teardown() -> None:
    from contextunity.cli.local import mcp

    previous = signal.getsignal(signal.SIGTERM)
    with mcp._termination_signals_as_exceptions() as termination:
        active = signal.getsignal(signal.SIGTERM)
        assert active != previous
        termination.tearing_down = True
        assert callable(active)
        active(signal.SIGTERM, None)
        assert termination.signum == signal.SIGTERM
        assert signal.getsignal(signal.SIGTERM) == active

    assert signal.getsignal(signal.SIGTERM) == previous
