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


def _cfg(on: bool) -> SimpleNamespace:
    return SimpleNamespace(forge=SimpleNamespace(mcp_enabled=on, mcp_port=8301))


def _env() -> dict[str, str]:
    return {
        "CU_FORGE_MCP_BEARER": "operator-token",
        "CU_FORGE_BOOTSTRAP_BEARER": "operator-token",
        "MCP_PORT": "8301",
        "CU_EMBEDDED": "0",
    }


def _dead() -> subprocess.Popen[bytes]:
    p = subprocess.Popen(["true"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _ = p.wait(timeout=5)
    return p


def _patch_spawn(mp: pytest.MonkeyPatch, t: _SpawnTracker, *, on: bool) -> None:
    from contextunity.cli.local import forge

    mp.setattr("contextunity.cli.config.get_cli_config", lambda: _cfg(on))
    mp.setattr(forge, "_build_forge_env", lambda **_: _env())
    mp.setattr(forge, "_spawn_forge_subprocess", t.spawn)
    mp.setattr(forge, "build_service_command", lambda _n: (["forge-mcp"], None))


@pytest.mark.parametrize(
    ("caller", "config_on", "override"),
    [("service", True, None), ("service", False, True), ("mcp_supervisor", False, None)],
    ids=["config", "override", "mcp-supervisor"],
)
def test_enabled_http_mcp_callers_spawn_worker_before_mcp(
    monkeypatch: pytest.MonkeyPatch, caller: str, config_on: bool, override: bool | None
) -> None:
    from contextunity.cli.local import forge, mcp_supervisor

    t = _SpawnTracker()
    _patch_spawn(monkeypatch, t, on=config_on)
    if caller == "mcp_supervisor":
        monkeypatch.setattr(mcp_supervisor, "is_forge_available", lambda: True)
        monkeypatch.setattr(mcp_supervisor, "build_runtime_env_overrides", lambda: {})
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
            enabled_override=override,
        )
    assert [r[0] for r in t.records] == [forge.FORGE_DOCS_WORKER_NAME, "forge-mcp"]
    assert t.records[0][1] == list(forge.FORGE_DOCS_WORKER_COMMAND)
    assert t.records[0][2] is None


@pytest.mark.parametrize(
    ("config_on", "override"),
    [(False, None), (True, False)],
    ids=["config-off", "override-off"],
)
def test_disabled_http_mcp_spawns_neither(
    monkeypatch: pytest.MonkeyPatch, config_on: bool, override: bool | None
) -> None:
    from contextunity.cli.local import forge

    t = _SpawnTracker()
    _patch_spawn(monkeypatch, t, on=config_on)
    forge.start_forge_mcp_service(
        mode="embedded",
        env_overrides={},
        subprocesses={},
        reader_tasks={},
        stream_output_fn=_noop,
        enabled_override=override,
    )
    assert t.records == []


def test_local_supervisor_forwards_mcp_enabled_override(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.cli.local.supervisor import LocalSupervisor

    calls: list[bool | None] = []

    def capture(
        *,
        mode: str,
        env_overrides: dict[str, str],
        subprocesses: dict[str, subprocess.Popen[bytes]],
        reader_tasks: dict[str, asyncio.Task[None]],
        stream_output_fn: StreamFn,
        enabled_override: bool | None = None,
    ) -> None:
        _ = mode, env_overrides, subprocesses, reader_tasks, stream_output_fn
        calls.append(enabled_override)

    monkeypatch.setattr("contextunity.cli.local.supervisor.is_forge_available", lambda: True)
    monkeypatch.setattr("contextunity.cli.local.supervisor.start_forge_service", lambda **_: None)
    monkeypatch.setattr("contextunity.cli.local.supervisor.start_forge_mcp_service", capture)
    monkeypatch.setattr("contextunity.cli.local.supervisor.build_runtime_env_overrides", lambda: {})
    for flag in (True, False, None):
        s = LocalSupervisor.__new__(LocalSupervisor)
        s.mcp_enabled = flag
        s.subprocesses = {}
        s.reader_tasks = {}
        s._start_forge(mode="subprocess")
    assert calls == [True, False, None]


@pytest.mark.asyncio
async def test_reload_uses_exact_worker_command_and_forge_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local.forge import FORGE_DOCS_WORKER_COMMAND, FORGE_DOCS_WORKER_NAME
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
    s.subprocesses = {FORGE_DOCS_WORKER_NAME: _dead()}
    s.reader_tasks = {}
    monkeypatch.setattr(s, "stream_output", _noop)
    s._restart_service(FORGE_DOCS_WORKER_NAME)
    assert got_cmd == list(FORGE_DOCS_WORKER_COMMAND)
    assert got_cwd is None and got_env == expected
    assert s.subprocesses[FORGE_DOCS_WORKER_NAME] is restarted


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
    from contextunity.cli.local.forge import FORGE_DOCS_WORKER_NAME
    from contextunity.cli.local.supervisor import LocalSupervisor

    restarts: list[str] = []
    procs: dict[str, subprocess.Popen[bytes]] = {"forge": _dead(), "forge-mcp": _dead()}
    if with_worker:
        procs[FORGE_DOCS_WORKER_NAME] = _dead()
    s = LocalSupervisor.__new__(LocalSupervisor)
    s.subprocesses, s.reader_tasks = procs, {}
    monkeypatch.setattr(s, "_restart_service", restarts.append)
    s._on_file_change(changed)
    assert tuple("worker" if n == FORGE_DOCS_WORKER_NAME else n for n in restarts) == expected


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
    monkeypatch.setattr(mcp.subprocess, "run", forbid)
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
        return _FakeProcess(pid=9, exit_code=0)

    def run(*_a: object, **_k: object) -> SimpleNamespace:
        events.append("forge_spawn")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", acquire)
    monkeypatch.setattr("contextunity.cli.local.doc_embeddings.start_doc_embedding_thread", emb)
    monkeypatch.setattr(mcp, "build_forge_subprocess_env", lambda **_: {"CU_FORGE_MCP_BEARER": "t"})
    monkeypatch.setattr(mcp, "_start_docs_worker", worker)
    monkeypatch.setattr(mcp, "_terminate_docs_worker", lambda _w: events.append("docs_worker_stop"))
    monkeypatch.setattr(mcp.subprocess, "run", run)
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

    def forge_run(*_args: object, **kwargs: object) -> SimpleNamespace:
        environment = kwargs["env"]
        assert isinstance(environment, dict)
        assert environment["CU_FORGE_LOCAL_MCP_LEASE_ID"] == "read-only-lease"
        assert "CU_FORGE_LOCAL_MCP_RUNTIME_STATE" in environment
        assert environment["CU_FORGE_LOCAL_MCP_WRITE_ENABLED"] == "0"
        events.append("forge_spawn")
        return SimpleNamespace(returncode=0)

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
    monkeypatch.setattr(mcp.subprocess, "run", forge_run)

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

    def forge_run(*_args: object, **kwargs: object) -> SimpleNamespace:
        environment = kwargs["env"]
        assert isinstance(environment, dict)
        assert environment["CU_FORGE_LOCAL_MCP_LEASE_ID"] == "unknown-capability-lease"
        events.append("forge_spawn")
        return SimpleNamespace(returncode=0)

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
    monkeypatch.setattr(mcp.subprocess, "run", forge_run)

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
def test_terminate_docs_worker_process_group_is_bounded_and_non_raising(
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
    mcp._terminate_docs_worker(w)  # must not raise
    assert events == [f"killpg:42:{s}" for s in sigs]
    assert w.wait_timeouts == list(timeouts)
