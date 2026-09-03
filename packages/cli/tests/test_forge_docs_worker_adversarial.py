"""Public fail-closed contracts for the local Forge documentation worker."""

from __future__ import annotations

import asyncio
import os
import selectors
import subprocess
import sys
from collections.abc import Awaitable, Callable
from types import SimpleNamespace

import pytest


class _NoReadySelector:
    """Selector boundary fake that immediately reports no readable descriptors."""

    def __init__(self) -> None:
        self.registered: list[tuple[int, int]] = []
        self.timeouts: list[float | None] = []

    def __enter__(self) -> _NoReadySelector:
        return self

    def __exit__(self, _type: object, _value: object, _traceback: object) -> None:
        self.close()

    def register(
        self,
        fileobj: int,
        events: int,
        data: object | None = None,
    ) -> selectors.SelectorKey:
        self.registered.append((fileobj, events))
        return selectors.SelectorKey(fileobj, fileobj, events, data)

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        self.timeouts.append(timeout)
        return []

    def close(self) -> None:
        return None


async def _noop(_name: str, _process: subprocess.Popen[bytes]) -> None:
    return None


def _read_readiness(
    payload: bytes,
    *,
    immediate_timeout: bool = False,
    monkeypatch: pytest.MonkeyPatch | None = None,
) -> str:
    from contextunity.cli.local import forge

    read_fd, write_fd = os.pipe()
    process = subprocess.Popen(["true"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if immediate_timeout:
            assert monkeypatch is not None
            selector = _NoReadySelector()
            monkeypatch.setattr(forge.selectors, "DefaultSelector", lambda: selector)
        else:
            os.write(write_fd, payload)
            os.close(write_fd)
            write_fd = -1
        return forge.read_forge_jobs_worker_readiness(read_fd, process)
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)
        process.wait(timeout=1)


@pytest.mark.parametrize(
    ("payload", "expected", "immediate_timeout"),
    [
        (b'{"schema":1,"state":"active"}\n', "active", False),
        (b'{"schema":1,"state":"standby"}\n', "standby", False),
        (b"", "ended before a result", False),
        (b"not-json\n", "malformed readiness", False),
        (b'{"schema":1,"state":"active"}\nextra', "multiple readiness", False),
        (b'{"schema":1,"state":"failure","code":"lock_failed","details":"unexpected"}\n', "malformed readiness", False),
        (
            b'{"schema":1,"state":"failure","code":"CONFIGURATION_ERROR",'
            b'"diagnostic":{"code":"CONFIGURATION_ERROR","message":"Bearer token"}}\n',
            "malformed readiness",
            False,
        ),
        (b"", "timed out", True),
    ],
)
def test_readiness_frame_accepts_only_bounded_safe_protocol(
    monkeypatch: pytest.MonkeyPatch,
    payload: bytes,
    expected: str,
    immediate_timeout: bool,
) -> None:
    if expected in {"active", "standby"}:
        assert _read_readiness(payload) == expected
    else:
        with pytest.raises(RuntimeError, match=expected):
            _read_readiness(payload, immediate_timeout=immediate_timeout, monkeypatch=monkeypatch)


@pytest.mark.parametrize(
    ("message", "expected", "unknown_failure"),
    [
        ("Forge workspace manifest has an invalid schema", "Forge workspace manifest has an invalid schema", False),
        ("Bearer token material rejected", "CONFIGURATION_ERROR", False),
        ("arbitrary-secret-value", "RuntimeError", True),
    ],
)
def test_worker_projects_only_safe_contextunity_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
    message: str,
    expected: str,
    unknown_failure: bool,
) -> None:
    from contextunity.cli.local import forge_jobs_worker
    from contextunity.core.exceptions import ConfigurationError

    read_fd, write_fd = os.pipe()

    def fail_activation(service: str) -> None:
        assert service == "forge"
        raise ConfigurationError(message)

    def fail_contract() -> str:
        raise RuntimeError(message)

    try:
        monkeypatch.setenv("CU_FORGE_JOBS_READINESS_FD", str(write_fd))
        if unknown_failure:
            monkeypatch.setattr(
                forge_jobs_worker,
                "require_inherited_local_mcp_write_contract",
                fail_contract,
            )
        else:
            monkeypatch.setattr(
                forge_jobs_worker,
                "require_inherited_local_mcp_write_contract",
                lambda: f"sha256:{'a' * 64}",
            )
            monkeypatch.setattr(
                "contextunity.cli.local.activation.activate_local_service_config",
                fail_activation,
            )

        with pytest.raises(RuntimeError if unknown_failure else ConfigurationError, match=message):
            forge_jobs_worker.run_local_forge_jobs_worker()
        write_fd = -1

        diagnostic = _read_worker_failure(read_fd)
        assert expected in diagnostic
        if "Bearer" in message or unknown_failure:
            assert message not in diagnostic
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)


def _read_worker_failure(read_fd: int) -> str:
    from contextunity.cli.local.forge import read_forge_jobs_worker_readiness

    process = subprocess.Popen(["true"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with pytest.raises(RuntimeError) as raised:
            read_forge_jobs_worker_readiness(read_fd, process)
        return str(raised.value)
    finally:
        process.wait(timeout=1)


def test_isolated_worker_environment_excludes_ambient_credentials() -> None:
    from contextunity.cli.local.forge_credentials import build_isolated_docs_worker_env

    environment = build_isolated_docs_worker_env(
        env_overrides={
            "CU_BRAIN_GRPC_URL": "127.0.0.1:50151",
            "CU_CONTEXTUNITY_CONFIG_FILE": "/config/contextunity.yml",
            "CU_PLATFORM_SECRET": "ambient-secret",
            "CU_FORGE_MCP_BEARER": "ambient-bearer",
        },
        service_bearer="worker-bearer",
    )

    assert environment == {
        "CU_BRAIN_GRPC_URL": "127.0.0.1:50151",
        "CU_CONTEXTUNITY_CONFIG_FILE": "/config/contextunity.yml",
        "FORGE_DOCS_SERVICE_BEARER": "worker-bearer",
    }


@pytest.mark.parametrize(
    ("readiness", "expected_events"),
    [
        (b'{"schema":1,"state":"active"}\n', ["forge-jobs-worker", "forge-mcp"]),
        (b'{"schema":1,"state":"failure","code":"lock_failed"}\n', ["forge-jobs-worker"]),
    ],
)
def test_public_forge_start_waits_for_worker_readiness_and_reaps_failure(
    monkeypatch: pytest.MonkeyPatch,
    readiness: bytes,
    expected_events: list[str],
) -> None:
    from contextunity.cli.local import forge

    events: list[str] = []
    children: list[subprocess.Popen[bytes]] = []
    subprocesses: dict[str, subprocess.Popen[bytes]] = {}
    worker_child: subprocess.Popen[bytes] | None = None

    def spawn(
        *,
        name: str,
        cmd: list[str],
        cwd: str | None,
        env: dict[str, str],
        subprocesses: dict[str, subprocess.Popen[bytes]],
        reader_tasks: dict[str, asyncio.Task[None]],
        stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
        pass_fds: tuple[int, ...] = (),
    ) -> None:
        nonlocal worker_child

        _ = cmd, cwd, env, reader_tasks, stream_output_fn
        events.append(name)
        if pass_fds:
            os.write(pass_fds[0], readiness)
        child = subprocess.Popen(
            [sys.executable, "-c", "import signal; signal.pause()"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        children.append(child)
        if name == forge.FORGE_JOBS_WORKER_NAME:
            worker_child = child
        subprocesses[name] = child

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(forge=SimpleNamespace(mcp_port=8301)),
    )
    monkeypatch.setattr(forge, "_spawn_forge_subprocess", spawn)

    def service_command(service: str) -> tuple[list[str], None]:
        assert service == "forge-mcp"
        return ["forge-mcp"], None

    monkeypatch.setattr(forge, "build_service_command", service_command)

    try:
        if readiness.endswith(b'"active"}\n'):
            forge.start_forge_mcp_service(
                mode="embedded",
                env_overrides={},
                subprocesses=subprocesses,
                reader_tasks={},
                stream_output_fn=_noop,
                isolated_local_mcp=True,
                docs_read_bearer="reader",
                docs_worker_bearer="writer",
            )
        else:
            with pytest.raises(RuntimeError, match="lock_failed"):
                forge.start_forge_mcp_service(
                    mode="embedded",
                    env_overrides={},
                    subprocesses=subprocesses,
                    reader_tasks={},
                    stream_output_fn=_noop,
                    isolated_local_mcp=True,
                    docs_read_bearer="reader",
                    docs_worker_bearer="writer",
                )
            assert worker_child is not None
            assert worker_child.returncode is not None
        assert events == expected_events
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
            child.wait(timeout=1)
