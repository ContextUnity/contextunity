"""Adversarial contracts for Forge docs-worker ownership (strict-typed).

Evidence: enabled HTTP MCP callers spawn worker before MCP (disabled spawns
neither); LocalSupervisor reload uses exact worker command/env and forge-stack
restart includes worker when present; stdio missing bearer fails before
ownership and success path cleanup order; process-group TERM/KILL escalation
raises if its worker remains live.
"""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture(autouse=True)
def _runtime_operational_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "contextunity.cli.local.mcp_brain_runtime.runtime_operational_env",
        lambda *_args, **_kwargs: {
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
            "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS": "300",
            "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS": "2000",
            "CU_FORGE_JOBS_IDLE_POLL_MS": "100",
            "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED": "0",
        },
    )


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
        pass_fds: tuple[int, ...] = (),
    ) -> None:
        _ = env, reader_tasks, stream_output_fn
        self.records.append((name, list(cmd), cwd))
        if pass_fds:
            import os

            os.write(pass_fds[0], b'{"schema":1,"state":"active"}\n')
        subprocesses[name] = _FakeProcess()


async def _noop(_n: str, _p: subprocess.Popen[bytes]) -> None:
    return None


@pytest.mark.parametrize("state", ("active", "standby"))
def test_readiness_pipe_accepts_one_valid_state(state: str) -> None:
    from contextunity.cli.local.forge import read_forge_jobs_worker_readiness

    read_fd, write_fd = os.pipe()
    try:
        os.write(write_fd, f'{{"schema":1,"state":"{state}"}}\n'.encode())
        os.close(write_fd)
        write_fd = -1
        assert read_forge_jobs_worker_readiness(read_fd, _FakeProcess()) == state
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (b'{"schema":1,"state":"failure","code":"lock_failed"}\n', "lock_failed"),
        (b"not-json\n", "malformed readiness"),
        (b'{"schema":1,"state":"active"}\nextra', "multiple readiness"),
        (b"", "ended before a result"),
        (b'{"schema":1,"schema":1,"state":"active"}\n', "malformed readiness"),
        (
            b'{"schema":1,"state":"failure","code":"lock_failed",'
            b'"diagnostic":{"code":"lock_failed","message":"Worker unavailable",'
            b'"message":"Worker unavailable"}}\n',
            "malformed readiness",
        ),
    ],
)
def test_readiness_pipe_rejects_failure_malformed_and_eof(payload: bytes, message: str) -> None:
    from contextunity.cli.local.forge import read_forge_jobs_worker_readiness

    read_fd, write_fd = os.pipe()
    try:
        if payload:
            os.write(write_fd, payload)
        os.close(write_fd)
        write_fd = -1
        with pytest.raises(RuntimeError, match=message):
            read_forge_jobs_worker_readiness(read_fd, _FakeProcess(exit_code=7))
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)


def test_readiness_pipe_accepts_safe_failure_diagnostic() -> None:
    from contextunity.cli.local.forge import read_forge_jobs_worker_readiness

    read_fd, write_fd = os.pipe()
    try:
        os.write(
            write_fd,
            b'{"schema":1,"state":"failure","code":"CONFIGURATION_ERROR",'
            b'"diagnostic":{"code":"CONFIGURATION_ERROR",'
            b'"message":"Forge workspace manifest has an invalid schema"}}\n',
        )
        os.close(write_fd)
        write_fd = -1
        with pytest.raises(RuntimeError) as raised:
            read_forge_jobs_worker_readiness(read_fd, _FakeProcess(exit_code=7))
        assert str(raised.value) == (
            "Forge jobs worker startup failed: CONFIGURATION_ERROR: Forge workspace manifest has an invalid schema"
        )
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)


@pytest.mark.parametrize(
    "message",
    (
        "Bearer boundedreader",
        "token material rejected",
        "upstream returned sk-" + ("a" * 32),
        "upstream returned " + ("a" * 32),
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJmb3JnZSJ9.dGVzdHNpZ25hdHVyZQ",
    ),
)
def test_readiness_pipe_rejects_secret_shaped_diagnostic(message: str) -> None:
    from contextunity.cli.local.forge import read_forge_jobs_worker_readiness

    read_fd, write_fd = os.pipe()
    try:
        os.write(
            write_fd,
            (
                '{"schema":1,"state":"failure","code":"CONFIGURATION_ERROR",'
                '"diagnostic":{"code":"CONFIGURATION_ERROR","message":"'
                f"{message}" + '"}}\n'
            ).encode(),
        )
        os.close(write_fd)
        write_fd = -1
        with pytest.raises(RuntimeError, match="malformed readiness") as raised:
            read_forge_jobs_worker_readiness(read_fd, _FakeProcess(exit_code=7))
        assert message not in str(raised.value)
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)


@pytest.mark.parametrize(
    "payload",
    [
        b'{"schema":1,"state":"failure","code":"lock_failed","details":"unexpected"}\n',
        b'{"schema":1,"state":"failure","code":"lock_failed",'
        b'"diagnostic":{"code":"lock_failed","message":"Worker unavailable","details":"unexpected"}}\n',
        b'{"schema":1,"state":"failure","code":"lock_failed",'
        b'"diagnostic":{"code":"other_failure","message":"Worker unavailable"}}\n',
        b'{"schema":true,"state":"failure","code":"lock_failed"}\n',
    ],
)
def test_readiness_pipe_rejects_unexpected_failure_diagnostic_fields(payload: bytes) -> None:
    from contextunity.cli.local.forge import read_forge_jobs_worker_readiness

    read_fd, write_fd = os.pipe()
    try:
        os.write(write_fd, payload)
        os.close(write_fd)
        write_fd = -1
        with pytest.raises(RuntimeError, match="malformed readiness"):
            read_forge_jobs_worker_readiness(read_fd, _FakeProcess(exit_code=7))
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)


def test_worker_failure_preserves_only_safe_contextunity_diagnostic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge, forge_jobs_worker
    from contextunity.core.exceptions import ConfigurationError

    secret = "Bearer local-mcp-secret-never-forward"
    read_fd, write_fd = os.pipe()

    def fail_activation(_service: str) -> None:
        raise ConfigurationError(
            "Forge workspace manifest has an invalid schema",
            bearer=secret,
            environment={"FORGE_DOCS_SERVICE_BEARER": secret},
        )

    try:
        monkeypatch.setenv("CU_FORGE_JOBS_READINESS_FD", str(write_fd))
        monkeypatch.setattr(
            forge_jobs_worker,
            "require_inherited_local_mcp_write_contract",
            lambda: f"sha256:{'a' * 64}",
        )
        monkeypatch.setattr(
            "contextunity.cli.local.activation.activate_local_service_config",
            fail_activation,
        )

        with pytest.raises(ConfigurationError, match="workspace manifest"):
            forge_jobs_worker.run_local_forge_jobs_worker()
        write_fd = -1  # The reporter owns and closes the inherited worker descriptor.

        with pytest.raises(RuntimeError) as raised:
            forge.read_forge_jobs_worker_readiness(read_fd, _FakeProcess(exit_code=7))

        diagnosis = str(raised.value)
        assert "CONFIGURATION_ERROR" in diagnosis
        assert "workspace manifest" in diagnosis
        assert secret not in diagnosis
        assert "bearer" not in diagnosis.lower()
        assert "secret" not in diagnosis.lower()
        assert "environment" not in diagnosis
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)


@pytest.mark.parametrize(
    "message",
    (
        "Bearer boundedreader",
        "token material rejected",
        "upstream returned sk-" + ("a" * 32),
        "upstream returned " + ("a" * 32),
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJmb3JnZSJ9.dGVzdHNpZ25hdHVyZQ",
    ),
)
def test_worker_rejects_secret_shaped_contextunity_diagnostic(
    monkeypatch: pytest.MonkeyPatch,
    message: str,
) -> None:
    from contextunity.cli.local import forge, forge_jobs_worker
    from contextunity.core.exceptions import ConfigurationError

    read_fd, write_fd = os.pipe()

    def fail_activation(_service: str) -> None:
        raise ConfigurationError(message)

    try:
        monkeypatch.setenv("CU_FORGE_JOBS_READINESS_FD", str(write_fd))
        monkeypatch.setattr(
            forge_jobs_worker,
            "require_inherited_local_mcp_write_contract",
            lambda: f"sha256:{'a' * 64}",
        )
        monkeypatch.setattr(
            "contextunity.cli.local.activation.activate_local_service_config",
            fail_activation,
        )

        with pytest.raises(ConfigurationError) as raised:
            forge_jobs_worker.run_local_forge_jobs_worker()
        assert raised.value.message == message
        write_fd = -1

        with pytest.raises(RuntimeError) as raised:
            forge.read_forge_jobs_worker_readiness(read_fd, _FakeProcess(exit_code=7))

        assert str(raised.value) == "Forge jobs worker startup failed: CONFIGURATION_ERROR"
        assert message not in str(raised.value)
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)


def test_worker_unknown_failure_reports_only_its_class_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge, forge_jobs_worker

    secret = "unknown-exception-secret-never-forward"
    read_fd, write_fd = os.pipe()

    def fail_contract() -> str:
        raise RuntimeError(secret)

    try:
        monkeypatch.setenv("CU_FORGE_JOBS_READINESS_FD", str(write_fd))
        monkeypatch.setattr(
            forge_jobs_worker,
            "require_inherited_local_mcp_write_contract",
            fail_contract,
        )

        with pytest.raises(RuntimeError, match=secret):
            forge_jobs_worker.run_local_forge_jobs_worker()
        write_fd = -1  # The reporter owns and closes the inherited worker descriptor.

        with pytest.raises(RuntimeError) as raised:
            forge.read_forge_jobs_worker_readiness(read_fd, _FakeProcess(exit_code=7))

        assert str(raised.value) == "Forge jobs worker startup failed: RuntimeError"
        assert secret not in str(raised.value)
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)


def test_readiness_pipe_timeout_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.cli.local import forge

    class _NeverReadySelector:
        def __enter__(self) -> "_NeverReadySelector":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def register(self, *_args: object) -> None:
            return None

        def select(self, _timeout: float | None = None) -> list[object]:
            return []

    read_fd, write_fd = os.pipe()
    monkeypatch.setattr(forge.selectors, "DefaultSelector", _NeverReadySelector)
    try:
        with pytest.raises(RuntimeError, match="timed out"):
            forge.read_forge_jobs_worker_readiness(read_fd, _FakeProcess())
    finally:
        os.close(read_fd)
        os.close(write_fd)


def test_forge_starts_only_after_worker_readiness_receipt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge

    events: list[str] = []
    subprocesses: dict[str, subprocess.Popen[bytes]] = {}

    def spawn(**kwargs: object) -> None:
        name = str(kwargs["name"])
        events.append(f"spawn:{name}")
        subprocess_map = kwargs["subprocesses"]
        assert isinstance(subprocess_map, dict)
        subprocess_map[name] = _FakeProcess()
        pass_fds = kwargs.get("pass_fds", ())
        assert isinstance(pass_fds, tuple)
        if pass_fds:
            events.append("receipt:active")
            os.write(pass_fds[0], b'{"schema":1,"state":"active"}\n')

    monkeypatch.setattr("contextunity.cli.config.get_cli_config", _cfg)
    monkeypatch.setattr(forge, "_build_forge_env", lambda **_: _env())
    monkeypatch.setattr(forge, "_spawn_forge_subprocess", spawn)
    monkeypatch.setattr(forge, "build_service_command", lambda _name: (["forge-mcp"], None))

    forge.start_forge_mcp_service(
        mode="embedded",
        env_overrides={},
        subprocesses=subprocesses,
        reader_tasks={},
        stream_output_fn=_noop,
    )

    assert events == [
        "spawn:forge-jobs-worker",
        "receipt:active",
        "spawn:forge-mcp",
    ]


def test_failed_worker_readiness_reaps_child_and_never_starts_forge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge

    events: list[str] = []
    subprocesses: dict[str, subprocess.Popen[bytes]] = {}
    worker = _FakeProcess(exit_code=7)

    def spawn(**kwargs: object) -> None:
        name = str(kwargs["name"])
        events.append(f"spawn:{name}")
        subprocess_map = kwargs["subprocesses"]
        assert isinstance(subprocess_map, dict)
        subprocess_map[name] = worker
        pass_fds = kwargs.get("pass_fds", ())
        assert isinstance(pass_fds, tuple)
        os.write(pass_fds[0], b'{"schema":1,"state":"failure","code":"lock_failed"}\n')

    monkeypatch.setattr("contextunity.cli.config.get_cli_config", _cfg)
    monkeypatch.setattr(forge, "_build_forge_env", lambda **_: _env())
    monkeypatch.setattr(forge, "_spawn_forge_subprocess", spawn)
    monkeypatch.setattr(forge, "_stop_failed_worker", lambda proc: events.append("reap") if proc is worker else None)

    with pytest.raises(RuntimeError, match="lock_failed"):
        forge.start_forge_mcp_service(
            mode="embedded",
            env_overrides={},
            subprocesses=subprocesses,
            reader_tasks={},
            stream_output_fn=_noop,
        )

    assert events == ["spawn:forge-jobs-worker", "reap"]
    assert subprocesses == {}


def _cfg() -> SimpleNamespace:
    return SimpleNamespace(
        forge=SimpleNamespace(
            mcp_port=8301,
            mcp_brain_port=50151,
            mcp_brain_runtime_dir=Path("/runtime/test"),
        )
    )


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


def test_http_mcp_starts_jobs_worker_before_mcp(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.cli.local import forge

    t = _SpawnTracker()
    _patch_spawn(monkeypatch, t)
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


def test_isolated_http_mcp_preserves_runtime_contract_without_ambient_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The bounded reader token reaches Forge's actual HTTP auth setting."""
    from contextunity.cli.local import forge

    spawned: dict[str, dict[str, str]] = {}

    def spawn(**kwargs: object) -> None:
        name = kwargs["name"]
        env = kwargs["env"]
        assert isinstance(name, str)
        assert isinstance(env, dict)
        spawned[name] = env
        subprocesses = kwargs["subprocesses"]
        assert isinstance(subprocesses, dict)
        pass_fds = kwargs.get("pass_fds", ())
        assert isinstance(pass_fds, tuple)
        if pass_fds:
            import os

            os.write(pass_fds[0], b'{"schema":1,"state":"active"}\n')
        subprocesses[name] = _FakeProcess()

    monkeypatch.setattr("contextunity.cli.config.get_cli_config", _cfg)
    monkeypatch.setattr(forge, "_spawn_forge_subprocess", spawn)
    monkeypatch.setattr(forge, "build_service_command", lambda _name: (["forge-mcp"], None))
    runtime_env = {
        "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
        "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
        "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
        "CU_FORGE_MCP_RUNTIME_DIR": "/runtime/test",
        "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS": "0",
        "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS": "0",
        "CU_FORGE_JOBS_IDLE_POLL_MS": "5000",
        "PATH": "/usr/bin",
        "REDIS_ENABLED": "0",
    }
    forge.start_forge_mcp_service(
        mode="embedded",
        env_overrides={"CU_FORGE_MCP_BEARER": "ambient", **runtime_env},
        subprocesses={},
        reader_tasks={},
        stream_output_fn=_noop,
        isolated_local_mcp=True,
        docs_read_bearer="reader",
        docs_worker_bearer="writer",
        docs_worker_env_overrides=runtime_env,
    )

    assert spawned["forge-mcp"] == {
        "FORGE_DOCS_READ_BEARER": "reader",
        "CU_FORGE_MCP_BEARER": "reader",
        **runtime_env,
    }
    readiness_fd = spawned[forge.FORGE_JOBS_WORKER_NAME].pop("CU_FORGE_JOBS_READINESS_FD")
    assert readiness_fd.isdecimal()
    assert spawned[forge.FORGE_JOBS_WORKER_NAME] == {
        "FORGE_DOCS_SERVICE_BEARER": "writer",
        **runtime_env,
    }


def test_mcp_supervisor_routes_embeddings_to_the_worker_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_supervisor
    from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext

    captured: dict[str, object] = {}
    monkeypatch.setattr(mcp_supervisor, "is_forge_available", lambda: True)
    config_locators = {
        "CU_CONTEXTUNITY_CONFIG_FILE": "/config/contextunity.yml",
        "CU_CONFIG_DIR": "/config",
        "CU_FORGE_CONFIG_FILE": "/config/forge.yml",
        "CU_WORKER_CONFIG_FILE": "/config/worker.yml",
        "CONTEXTUNITY_CONFIG_DIR": "/config",
    }
    monkeypatch.setattr(mcp_supervisor, "build_mcp_runtime_env_overrides", lambda **_kwargs: dict(config_locators))
    monkeypatch.setattr(mcp_supervisor, "local_mcp_platform_secret", lambda *_a, **_k: "s" * 64)
    monkeypatch.setattr(mcp_supervisor, "mint_local_forge_docs_read_bearer", lambda **_k: "reader")
    monkeypatch.setattr(mcp_supervisor, "mint_local_forge_docs_service_bearer", lambda **_k: "writer")
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_brain_runtime_dir=Path("/runtime/test"),
            )
        ),
    )
    monkeypatch.setattr(
        "contextunity.cli.local.runtime_env.local_mcp_brain_url",
        lambda: "127.0.0.1:50151",
    )
    monkeypatch.setattr(
        mcp_supervisor,
        "start_forge_jobs_worker_service",
        lambda **kwargs: captured.update(kwargs) or "active",
    )
    monkeypatch.setattr(mcp_supervisor, "build_service_command", lambda _name: (["forge-mcp"], None))
    monkeypatch.setattr(
        mcp_supervisor.subprocess,
        "Popen",
        lambda *_args, **_kwargs: _FakeProcess(),
    )

    def consume(awaitable: object) -> None:
        close = getattr(awaitable, "close", None)
        if callable(close):
            close()

    monkeypatch.setattr(mcp_supervisor.asyncio, "ensure_future", consume)

    mcp_supervisor.start_forge_mcp(
        SimpleNamespace(
            subprocesses={},
            reader_tasks={},
            stream_output=_noop,
            workspace_root=Path("/linked/worktrees/contextunity"),
        ),
        mode="embedded",
        write_contract_context=LocalMcpWriteContractContext(
            runtime_state_path=Path("/runtime/state.json"), lease_id="writer-lease"
        ),
        write_enabled=True,
    )

    assert captured["isolated_local_mcp"] is True
    assert captured["service_bearer"] == "writer"
    assert captured["workspace_root"] == Path("/linked/worktrees/contextunity")
    assert captured["env_overrides"] == {
        "CU_BRAIN_GRPC_URL": "127.0.0.1:50151",
        "CU_FORGE_LOCAL_MCP_LEASE_ID": "writer-lease",
        "CU_FORGE_LOCAL_MCP_RUNTIME_STATE": "/runtime/state.json",
        "CU_FORGE_LOCAL_MCP_WRITE_ENABLED": "1",
        "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
        "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
        "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
        "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS": "300",
        "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS": "2000",
        "CU_FORGE_JOBS_IDLE_POLL_MS": "100",
        "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED": "0",
        **config_locators,
    }


def test_mcp_supervisor_confines_reader_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_supervisor
    from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext

    spawned: dict[str, str] = {}
    spawn_cwds: list[str] = []
    monkeypatch.setenv("CU_PLATFORM_SECRET", "platform-secret")
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", "operator")
    monkeypatch.setenv("FORGE_DOCS_SERVICE_BEARER", "writer")
    monkeypatch.setenv("UNRELATED_SECRET", "ambient")
    monkeypatch.setattr(mcp_supervisor, "is_forge_available", lambda: True)
    monkeypatch.setattr(
        mcp_supervisor,
        "build_mcp_runtime_env_overrides",
        lambda **_kwargs: {
            "CU_BRAIN_GRPC_URL": "127.0.0.1:50151",
            "CU_CONTEXTUNITY_CONFIG_FILE": "/config/contextunity.yml",
        },
    )
    monkeypatch.setattr(mcp_supervisor, "local_mcp_platform_secret", lambda *_a, **_k: "s" * 64)
    monkeypatch.setattr(mcp_supervisor, "mint_local_forge_docs_read_bearer", lambda **_k: "reader")
    monkeypatch.setattr(mcp_supervisor, "mint_local_forge_docs_service_bearer", lambda **_k: "writer")
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_brain_runtime_dir=Path("/runtime/test"),
            )
        ),
    )
    monkeypatch.setattr(
        "contextunity.cli.local.runtime_env.local_mcp_brain_url",
        lambda: "127.0.0.1:50151",
    )
    monkeypatch.setattr(mcp_supervisor, "start_forge_jobs_worker_service", lambda **_kwargs: "active")
    monkeypatch.setattr(mcp_supervisor, "build_service_command", lambda _name: (["forge-mcp"], None))

    def popen(_command: list[str], **kwargs: object) -> _FakeProcess:
        environment = kwargs["env"]
        assert isinstance(environment, dict)
        spawned.update(environment)
        cwd = kwargs["cwd"]
        assert isinstance(cwd, str)
        spawn_cwds.append(cwd)
        return _FakeProcess()

    monkeypatch.setattr(mcp_supervisor.subprocess, "Popen", popen)
    monkeypatch.setattr(mcp_supervisor.asyncio, "ensure_future", lambda awaitable: getattr(awaitable, "close")())

    mcp_supervisor.start_forge_mcp(
        SimpleNamespace(
            subprocesses={},
            reader_tasks={},
            stream_output=_noop,
            workspace_root=Path("/nested/contextunity"),
        ),
        mode="embedded",
        write_contract_context=LocalMcpWriteContractContext(
            runtime_state_path=Path("/runtime/state.json"), lease_id="writer-lease"
        ),
        write_enabled=True,
    )

    assert spawned == {
        "CU_BRAIN_GRPC_URL": "127.0.0.1:50151",
        "CU_FORGE_LOCAL_MCP_LEASE_ID": "writer-lease",
        "CU_FORGE_LOCAL_MCP_RUNTIME_STATE": "/runtime/state.json",
        "CU_FORGE_LOCAL_MCP_WRITE_ENABLED": "1",
        "FORGE_DOCS_READ_BEARER": "reader",
        "CU_FORGE_MCP_BEARER": "reader",
        "CU_CONTEXTUNITY_CONFIG_FILE": "/config/contextunity.yml",
        "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
        "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
        "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
        "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS": "300",
        "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS": "2000",
        "CU_FORGE_JOBS_IDLE_POLL_MS": "100",
        "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED": "0",
    }
    assert spawn_cwds == ["/nested/contextunity"]


def test_mcp_supervisor_starts_read_only_forge_with_rejection_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_supervisor
    from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext

    spawned: dict[str, str] = {}
    owner = SimpleNamespace(
        subprocesses={},
        reader_tasks={},
        stream_output=_noop,
        workspace_root=Path("/nested/contextunity"),
    )
    monkeypatch.setattr(mcp_supervisor, "is_forge_available", lambda: True)
    monkeypatch.setattr(mcp_supervisor, "build_mcp_runtime_env_overrides", lambda **_kwargs: {})
    monkeypatch.setattr(mcp_supervisor, "local_mcp_platform_secret", lambda *_a, **_k: "s" * 64)
    monkeypatch.setattr(mcp_supervisor, "mint_local_forge_docs_read_bearer", lambda **_k: "reader")
    monkeypatch.setattr(mcp_supervisor, "mint_local_forge_docs_service_bearer", lambda **_k: "writer")
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_brain_runtime_dir=Path("/runtime/test"),
            )
        ),
    )
    monkeypatch.setattr(
        "contextunity.cli.local.runtime_env.local_mcp_brain_url",
        lambda: "127.0.0.1:50151",
    )
    monkeypatch.setattr(
        mcp_supervisor,
        "start_forge_jobs_worker_service",
        lambda **_kwargs: pytest.fail("read-only lifecycle must not start a writer"),
    )
    monkeypatch.setattr(mcp_supervisor, "build_service_command", lambda _name: (["forge-mcp"], None))

    def popen(_command: list[str], **kwargs: object) -> _FakeProcess:
        environment = kwargs["env"]
        assert isinstance(environment, dict)
        spawned.update(environment)
        return _FakeProcess()

    monkeypatch.setattr(mcp_supervisor.subprocess, "Popen", popen)
    monkeypatch.setattr(mcp_supervisor.asyncio, "ensure_future", lambda awaitable: getattr(awaitable, "close")())

    bearer = mcp_supervisor.start_forge_mcp(
        owner,
        mode="embedded",
        write_contract_context=LocalMcpWriteContractContext(
            runtime_state_path=Path("/runtime/state.json"), lease_id="read-only-lease"
        ),
        write_enabled=False,
    )

    assert bearer == "reader"
    assert spawned["CU_FORGE_LOCAL_MCP_RUNTIME_STATE"] == "/runtime/state.json"
    assert spawned["CU_FORGE_LOCAL_MCP_LEASE_ID"] == "read-only-lease"
    assert spawned["CU_FORGE_LOCAL_MCP_WRITE_ENABLED"] == "0"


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

    monkeypatch.setattr(
        "contextunity.cli.local.supervisor_process.build_forge_subprocess_env", lambda **_: dict(expected)
    )
    monkeypatch.setattr("contextunity.cli.local.supervisor_process.subprocess.Popen", fake_popen)
    monkeypatch.setattr("contextunity.cli.local.supervisor_process.time.sleep", lambda _: None)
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
    from contextunity.cli.local import mcp, mcp_brain_runtime
    from contextunity.worker import config as worker_config

    mp.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_brain_port=50151,
                mcp_brain_read_deadline_ms=30_000,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-adversarial"),
                mcp_capacity_global=12,
                mcp_capacity_heavy=2,
                mcp_capacity_long_poll=4,
            )
        ),
    )
    mp.setattr("contextunity.cli.local.runtime_env.local_mcp_brain_url", lambda: "127.0.0.1:50151")
    mp.setattr(worker_config, "reset_config", lambda: None)
    mp.setattr(mcp_brain_runtime, "local_mcp_platform_secret", lambda *_a, **_k: "s" * 64)
    mp.setattr(mcp, "mint_local_forge_docs_service_bearer", lambda **_k: "generated-service-token")
    mp.setattr(mcp, "mint_local_forge_docs_read_bearer", lambda **_k: "generated-read-token")
    mp.setattr(mcp, "_credential_restart_delay", lambda _bearer: 86_100.0)


def _matching_worker_contract() -> str:
    """Return the semantic token exposed by a real local Brain lease."""
    from contextunity.cli.local.mcp_brain_contract import local_mcp_forge_worker_fingerprint

    return local_mcp_forge_worker_fingerprint()


def test_stdio_generates_bearer_and_starts_all_local_document_workers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    events: list[str] = []
    _patch_stdio(monkeypatch)

    class _Lease:
        lease_id = "local-stdio-lease"
        write_enabled = True
        worker_contract = _matching_worker_contract()

        @staticmethod
        def runtime_alive() -> bool:
            return True

        def release(self) -> None:
            events.append("brain_release")

    def acquire(*_a: object, **_k: object) -> _Lease:
        events.append("brain_acquire")
        return _Lease()

    worker_envs: list[dict[str, str]] = []

    def forge_run(*_a: object, **kwargs: object) -> int:
        environment = kwargs["env"]
        command = _a[0]
        assert isinstance(environment, dict)
        assert isinstance(command, list)
        assert environment["FORGE_DOCS_READ_BEARER"] == "generated-read-token"
        assert "CU_FORGE_MCP_BEARER" not in environment
        assert environment["FORGE_DOCS_SERVICE_BEARER"] == "generated-service-token"
        assert environment["CU_FORGE_LOCAL_MCP_WRITE_ENABLED"] == "1"
        assert environment["CU_FORGE_LOCAL_MCP_LEASE_ID"] == "local-stdio-lease"
        assert environment["CU_FORGE_LOCAL_MCP_RUNTIME_STATE"].endswith(".json")
        assert "CU_PLATFORM_SECRET" not in environment
        assert any(arg.startswith("--supervised-stdio-fd=") for arg in command)
        assert kwargs["pass_fds"]
        events.append("forge_spawn")
        return 0

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", acquire)
    monkeypatch.setattr(mcp, "build_forge_subprocess_env", lambda **_: {})
    monkeypatch.setattr(
        mcp,
        "_start_docs_worker",
        lambda env, **_kwargs: (
            worker_envs.append(dict(env)) or events.append("jobs_worker_start") or (_FakeProcess(pid=9), "active")
        ),
    )
    monkeypatch.setattr(mcp, "_terminate_docs_worker", lambda _worker: events.append("jobs_worker_stop"))
    monkeypatch.setattr(mcp, "_run_forge_with_supervision", forge_run)

    assert mcp._run_local_mcp_stdio(workspace_root=Path("/validated/contextunity")) == 0
    assert len(worker_envs) == 1
    assert worker_envs[0]["FORGE_DOCS_SERVICE_BEARER"] == "generated-service-token"
    assert "CU_FORGE_MCP_BEARER" not in worker_envs[0]
    assert "CU_PLATFORM_SECRET" not in worker_envs[0]
    assert worker_envs[0]["CU_FORGE_LOCAL_MCP_WRITE_ENABLED"] == "1"
    assert worker_envs[0]["CU_FORGE_LOCAL_MCP_WORKER_CONTRACT"] == _matching_worker_contract()
    assert events == [
        "brain_acquire",
        "jobs_worker_start",
        "forge_spawn",
        "jobs_worker_stop",
        "brain_release",
    ]


def test_stdio_success_releases_owned_resources_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    events: list[str] = []
    _patch_stdio(monkeypatch)

    class _Lease:
        lease_id = "active-lease"
        write_enabled = True
        worker_contract = _matching_worker_contract()

        @staticmethod
        def runtime_alive() -> bool:
            return True

        def release(self) -> None:
            events.append("brain_release")

    def acquire(
        endpoint: str,
        *,
        runtime_dir: Path,
        workspace_root: Path | None = None,
        brain_env_overrides: dict[str, str] | None = None,
    ) -> _Lease:
        assert endpoint == "127.0.0.1:50151"
        assert runtime_dir == Path("/runtime/contextunity-adversarial")
        assert brain_env_overrides == {
            "CU_PLATFORM_SECRET": "s" * 64,
            "CU_BRAIN_READ_BULKHEAD_DEADLINE_MS": "30000",
        }
        events.append("brain_acquire")
        return _Lease()

    def worker(_e: dict[str, str], **_kwargs: object) -> _FakeProcess:
        assert _e["CU_FORGE_LOCAL_MCP_WORKER_CONTRACT"] == _matching_worker_contract()
        events.append("docs_worker_spawn")
        return _FakeProcess(pid=9, exit_code=0), "active"

    def run(*_a: object, **_k: object) -> int:
        events.append("forge_spawn")
        return 0

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", acquire)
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
    assert mcp._run_local_mcp_stdio(workspace_root=Path("/validated/contextunity")) == 0
    assert events == [
        "brain_acquire",
        "docs_worker_spawn",
        "forge_spawn",
        "docs_worker_stop",
        "brain_release",
    ]


def test_stdio_mismatched_writer_exits_before_forge_initialization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    events: list[str] = []
    _patch_stdio(monkeypatch)

    class _Lease:
        lease_id = "read-only-lease"
        write_enabled = False

        @staticmethod
        def runtime_alive() -> bool:
            return True

        def release(self) -> None:
            events.append("brain_release")

    def acquire(
        endpoint: str,
        *,
        runtime_dir: Path,
        workspace_root: Path | None = None,
        brain_env_overrides: dict[str, str] | None = None,
    ) -> _Lease:
        assert endpoint == "127.0.0.1:50151"
        assert runtime_dir == Path("/runtime/contextunity-adversarial")
        assert brain_env_overrides == {
            "CU_PLATFORM_SECRET": "s" * 64,
            "CU_BRAIN_READ_BULKHEAD_DEADLINE_MS": "30000",
        }
        events.append("brain_acquire")
        return _Lease()

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", acquire)
    monkeypatch.setattr(mcp, "build_forge_subprocess_env", lambda **_: {"CU_FORGE_MCP_BEARER": "t"})
    monkeypatch.setattr(
        mcp,
        "_start_docs_worker",
        lambda _env, **_kwargs: pytest.fail("mismatched client must not start a docs worker"),
    )
    monkeypatch.setattr(
        mcp,
        "_run_forge_with_supervision",
        lambda *_args, **_kwargs: pytest.fail("mismatched client must exit before Forge initialization"),
    )

    with pytest.raises(RuntimeError, match="write contract is incompatible"):
        mcp._run_local_mcp_stdio(workspace_root=Path("/validated/contextunity"))
    assert events == ["brain_acquire", "brain_release"]


def test_stdio_lease_without_write_capability_starts_no_background_writers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    events: list[str] = []
    _patch_stdio(monkeypatch)

    class _Lease:
        lease_id = "unknown-capability-lease"

        @staticmethod
        def runtime_alive() -> bool:
            return True

        def release(self) -> None:
            events.append("brain_release")

    def acquire(
        endpoint: str,
        *,
        runtime_dir: Path,
        workspace_root: Path | None = None,
        brain_env_overrides: dict[str, str] | None = None,
    ) -> _Lease:
        assert endpoint == "127.0.0.1:50151"
        assert runtime_dir == Path("/runtime/contextunity-adversarial")
        assert brain_env_overrides == {
            "CU_PLATFORM_SECRET": "s" * 64,
            "CU_BRAIN_READ_BULKHEAD_DEADLINE_MS": "30000",
        }
        events.append("brain_acquire")
        return _Lease()

    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", acquire)
    monkeypatch.setattr(mcp, "build_forge_subprocess_env", lambda **_: {"CU_FORGE_MCP_BEARER": "t"})
    monkeypatch.setattr(
        mcp,
        "_start_docs_worker",
        lambda _env, **_kwargs: pytest.fail("unknown capability must not start a docs worker"),
    )
    monkeypatch.setattr(
        mcp,
        "_run_forge_with_supervision",
        lambda *_args, **_kwargs: pytest.fail("unknown capability must exit before Forge initialization"),
    )

    with pytest.raises(RuntimeError, match="write contract is incompatible"):
        mcp._run_local_mcp_stdio(workspace_root=Path("/validated/contextunity"))
    assert events == ["brain_acquire", "brain_release"]


@pytest.mark.parametrize(
    ("exit_code", "waits", "raise_on", "escalates", "timeouts"),
    [
        (0, (), frozenset(), False, (0.01,)),
        (None, (0,), frozenset(), False, (0.01,)),
        (None, (0,), frozenset({signal.SIGTERM}), False, (0.01,)),
        (None, (subprocess.TimeoutExpired, 0), frozenset(), True, (0.01, 0.01)),
        (None, (subprocess.TimeoutExpired, 0), frozenset({signal.SIGKILL}), True, (0.01, 0.01)),
    ],
    ids=["exited", "term-ok", "term-race", "escalate", "kill-race"],
)
def test_terminate_docs_worker_process_group_is_bounded(
    monkeypatch: pytest.MonkeyPatch,
    exit_code: int | None,
    waits: Sequence[WaitOutcome],
    raise_on: frozenset[signal.Signals],
    escalates: bool,
    timeouts: tuple[float, ...],
) -> None:
    from contextunity.cli.local import mcp, supervisor_process

    events: list[str] = []
    group_alive = exit_code is None

    def killpg(pid: int, sig: signal.Signals | int) -> None:
        nonlocal group_alive
        name = sig.name if isinstance(sig, signal.Signals) else str(sig)
        events.append(f"killpg:{pid}:{name}")
        if sig == 0:
            if group_alive:
                return
            raise ProcessLookupError(pid)
        if sig in raise_on:
            group_alive = False
            raise ProcessLookupError(pid)
        if sig is signal.SIGTERM and not escalates:
            group_alive = False
        if sig is signal.SIGKILL:
            group_alive = False

    monkeypatch.setattr(mcp.os, "killpg", killpg)
    monkeypatch.setattr(supervisor_process, "_PROCESS_GROUP_TERMINATE_GRACE_SECONDS", 0.01)
    monkeypatch.setattr(supervisor_process, "_PROCESS_GROUP_KILL_GRACE_SECONDS", 0.01)
    w = _FakeProcess(pid=42, exit_code=exit_code, wait_behavior=list(waits))
    mcp._terminate_docs_worker(w)  # must not raise
    assert events[0] == "killpg:42:SIGTERM"
    assert "killpg:42:0" in events
    assert ("killpg:42:SIGKILL" in events) is escalates
    assert w.wait_timeouts == list(timeouts)


def test_stdio_terminates_forge_when_jobs_worker_exits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp

    events: list[str] = []
    forge = _FakeProcess(pid=11, wait_behavior=[0])
    worker = _FakeProcess(pid=12, exit_code=7)

    monkeypatch.setattr(mcp.subprocess, "Popen", lambda *_args, **_kwargs: forge)

    def killpg(pid: int, sig: signal.Signals | int) -> None:
        name = sig.name if isinstance(sig, signal.Signals) else str(sig)
        events.append(f"killpg:{pid}:{name}")
        if sig == 0:
            raise ProcessLookupError(pid)

    monkeypatch.setattr(mcp.os, "killpg", killpg)

    with pytest.raises(mcp._MandatoryWriterExited, match="status 7"):
        mcp._run_forge_with_supervision(
            ["forge-mcp"],
            cwd=None,
            env={},
            docs_worker=worker,
            runtime_alive=lambda: True,
        )

    assert events == ["killpg:11:SIGTERM", "killpg:11:0"]
    assert forge.wait_timeouts == [5]


def test_stdio_retains_brain_lease_when_jobs_worker_survives_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    _patch_stdio(monkeypatch)
    released = False

    class _Lease:
        lease_id = "active-lease"
        write_enabled = True
        worker_contract = _matching_worker_contract()

        @staticmethod
        def runtime_alive() -> bool:
            return True

        def release(self) -> None:
            nonlocal released
            released = True

    worker = _FakeProcess(
        pid=12,
        wait_behavior=[subprocess.TimeoutExpired, subprocess.TimeoutExpired],
    )
    monkeypatch.setattr(mcp, "build_forge_subprocess_env", lambda **_kwargs: {})
    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", lambda *_a, **_k: _Lease())

    def start_docs_worker(env: dict[str, str], **_kwargs: object) -> tuple[_FakeProcess, str]:
        assert env["CU_FORGE_LOCAL_MCP_WORKER_CONTRACT"] == _matching_worker_contract()
        return worker, "active"

    monkeypatch.setattr(mcp, "_start_docs_worker", start_docs_worker)
    monkeypatch.setattr(mcp.subprocess, "Popen", lambda *_args, **_kwargs: _FakeProcess(pid=11, exit_code=0))
    monkeypatch.setattr(mcp.os, "killpg", lambda *_args: None)

    with pytest.raises(BaseExceptionGroup, match="lifecycle and cleanup failed"):
        mcp._run_local_mcp_stdio(workspace_root=Path("/validated/contextunity"))

    assert released is False
    assert worker.wait_timeouts == [5, 2]
