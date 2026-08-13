"""CLI ownership contracts for the separate Forge documentation worker."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import Awaitable, Callable
from types import SimpleNamespace

import pytest


def test_local_forge_env_mints_bounded_docs_worker_credential(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge
    from contextunity.core.permissions import brain_caller_permissions
    from contextunity.core.signing import HmacBackend
    from contextunity.core.token_utils import verify_token_string
    from contextunity.core.tokens import PlatformBound

    monkeypatch.delenv("FORGE_DOCS_SERVICE_BEARER", raising=False)
    monkeypatch.delenv("FORGE_PROJECT_ID", raising=False)
    monkeypatch.setattr(
        "contextunity.core.operator_credentials.load_profile_token",
        lambda: "operator-token",
    )
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            security=SimpleNamespace(platform_secret="local-platform-secret"),
            forge=SimpleNamespace(mcp_port=8301),
        ),
    )

    env = forge.build_forge_subprocess_env(env_overrides={"CU_EMBEDDED": "0"})

    bearer = env["FORGE_DOCS_SERVICE_BEARER"]
    token = verify_token_string(
        bearer,
        HmacBackend("platform", "local-platform-secret"),
    )
    assert token is not None
    assert token.permissions == brain_caller_permissions("forge_docs_writer")
    assert token.allowed_tenants == ("_doc",)
    assert token.user_id is None
    assert token.project_binding == PlatformBound()


def test_stdio_mcp_env_strips_inherited_credentials_and_writer_capabilities() -> None:
    from contextunity.cli.local.forge import build_stdio_mcp_read_env

    env = build_stdio_mcp_read_env(
        {
            "CU_FORGE_BOOTSTRAP_BEARER": "operator",
            "CU_FORGE_MCP_BEARER": "operator",
            "CU_PLATFORM_SECRET": "platform",
            "CU_PROJECT_SECRET": "project",
            "CU_TOKEN": "operator",
            "CU_OPERATOR_CREDENTIALS": "/private/credentials.json",
            "CREDENTIALS_DIRECTORY": "/private/credentials",
            "FORGE_DOCS_SERVICE_BEARER": "writer",
            "CU_FORGE_LOCAL_MCP_RUNTIME_STATE": "/private/state",
            "CU_FORGE_LOCAL_MCP_LEASE_ID": "write-lease",
            "CU_FORGE_LOCAL_MCP_WRITE_ENABLED": "1",
            "CU_BRAIN_EMBEDDING_API_KEY": "provider-key",
            "OPENAI_API_KEY": "provider-key",
            "POSTGRES_DSN": "postgresql://user:password@host/db",
            "ARBITRARY_SECRET": "must-not-reach-stdio",
            "UNRELATED_DSN": "postgresql://user:password@host/db",
            "CU_BRAIN_GRPC_URL": "127.0.0.1:50151",
        }
    )

    assert env == {"CU_BRAIN_GRPC_URL": "127.0.0.1:50151"}


def test_isolated_supervisor_mcp_spawns_independently_sanitized_children(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(forge=SimpleNamespace(mcp_enabled=True, mcp_port=8301)),
    )
    monkeypatch.setattr(forge, "build_service_command", lambda _name: (["child"], None))
    spawned: dict[str, dict[str, str]] = {}

    def spawn(**kwargs: object) -> None:
        name = str(kwargs["name"])
        env = kwargs["env"]
        subprocesses = kwargs["subprocesses"]
        assert isinstance(env, dict)
        assert isinstance(subprocesses, dict)
        spawned[name] = dict(env)
        pass_fds = kwargs.get("pass_fds", ())
        assert isinstance(pass_fds, tuple)
        if pass_fds:
            os.write(pass_fds[0], b'{"schema":1,"state":"active"}\n')
        subprocesses[name] = SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(forge, "_spawn_forge_subprocess", spawn)
    polluted = {
        "PATH": "/usr/bin",
        "CU_BRAIN_GRPC_URL": "127.0.0.1:50151",
        "CU_PLATFORM_SECRET": "runtime-secret",
        "CU_FORGE_MCP_BEARER": "operator",
        "CU_FORGE_BOOTSTRAP_BEARER": "operator",
        "FORGE_DOCS_SERVICE_BEARER": "inherited-writer",
        "OPENAI_API_KEY": "provider-secret",
        "POSTGRES_DSN": "postgresql://private",
        "REDIS_URL": "redis://private",
    }
    worker_settings = {
        **polluted,
        "CU_FORGE_LOCAL_MCP_RUNTIME_STATE": "/runtime/state.json",
        "CU_FORGE_LOCAL_MCP_LEASE_ID": "lease-1",
        "CU_FORGE_LOCAL_MCP_WRITE_ENABLED": "1",
    }

    forge.start_forge_mcp_service(
        mode="embedded",
        env_overrides=polluted,
        subprocesses={},
        reader_tasks={},
        stream_output_fn=lambda *_args: None,
        isolated_local_mcp=True,
        docs_read_bearer="reader",
        docs_worker_bearer="writer",
        docs_worker_env_overrides=worker_settings,
    )

    assert spawned["forge-mcp"] == {
        "PATH": "/usr/bin",
        "CU_BRAIN_GRPC_URL": "127.0.0.1:50151",
        "CU_FORGE_MCP_BEARER": "reader",
    }
    readiness_fd = spawned["forge-jobs-worker"].pop("CU_FORGE_JOBS_READINESS_FD")
    assert readiness_fd.isdecimal()
    assert spawned["forge-jobs-worker"] == {
        "PATH": "/usr/bin",
        "CU_BRAIN_GRPC_URL": "127.0.0.1:50151",
        "CU_FORGE_LOCAL_MCP_RUNTIME_STATE": "/runtime/state.json",
        "CU_FORGE_LOCAL_MCP_LEASE_ID": "lease-1",
        "CU_FORGE_LOCAL_MCP_WRITE_ENABLED": "1",
        "FORGE_DOCS_SERVICE_BEARER": "writer",
    }
    for forbidden in (
        "CU_FORGE_MCP_BEARER",
        "CU_FORGE_BOOTSTRAP_BEARER",
        "CU_PLATFORM_SECRET",
        "OPENAI_API_KEY",
        "POSTGRES_DSN",
        "REDIS_URL",
    ):
        assert forbidden not in spawned["forge-jobs-worker"]


def test_supervisor_starts_docs_worker_with_safe_forge_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge

    subprocesses: dict[str, subprocess.Popen[bytes]] = {}
    reader_tasks: dict[str, asyncio.Task[None]] = {}
    process = SimpleNamespace()
    captured: dict[str, object] = {}

    async def stream_output(_name: str, _proc: subprocess.Popen[bytes]) -> None:
        return None

    def fake_spawn(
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
        captured.update(name=name, cmd=cmd, cwd=cwd, env=env)
        _ = reader_tasks, stream_output_fn
        subprocesses[name] = process
        if pass_fds:
            os.write(pass_fds[0], b'{"schema":1,"state":"active"}\n')

    monkeypatch.setattr(
        forge,
        "_build_forge_env",
        lambda **_kwargs: {
            "CU_FORGE_BOOTSTRAP_BEARER": "operator-token",
            "CU_FORGE_MCP_BEARER": "operator-token",
            "CU_PLATFORM_SECRET": "platform-secret",
            "CU_PROJECT_SECRET": "legacy-platform-secret",
            "FORGE_DOCS_SERVICE_BEARER": "service-token",
            "ARBITRARY_SECRET": "must-not-reach-http-worker",
            "CU_BRAIN_URL": "127.0.0.1:50151",
        },
    )
    monkeypatch.setattr(forge, "_spawn_forge_subprocess", fake_spawn)

    forge.start_forge_jobs_worker_service(
        mode="subprocess",
        env_overrides={"CU_BRAIN_URL": "127.0.0.1:50151"},
        subprocesses=subprocesses,
        reader_tasks=reader_tasks,
        stream_output_fn=stream_output,
    )

    captured_env = captured["env"]
    assert isinstance(captured_env, dict)
    readiness_fd = captured_env.pop("CU_FORGE_JOBS_READINESS_FD")
    assert readiness_fd.isdecimal()
    assert captured == {
        "name": "forge-jobs-worker",
        "cmd": [
            sys.executable,
            "-m",
            "contextunity.cli.local.forge_jobs_worker",
        ],
        "cwd": None,
        "env": {
            "FORGE_DOCS_SERVICE_BEARER": "service-token",
            "CU_BRAIN_URL": "127.0.0.1:50151",
        },
    }


def test_local_jobs_worker_activates_forge_local_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_jobs_worker

    activated: list[str] = []
    expected_contract = f"sha256:{'a' * 64}"
    calls: list[tuple[bool, float, str]] = []

    def activate(service: str) -> None:
        activated.append(service)

    async def run_worker(
        *,
        once: bool,
        poll_seconds: float,
        active_guard: Callable[[], bool],
        worker_contract: str,
        readiness: Callable[[str], None],
        on_active: Callable[[], None],
    ) -> None:
        assert active_guard()
        readiness("active")
        on_active()
        calls.append((once, poll_seconds, worker_contract))

    monkeypatch.setattr(
        "contextunity.cli.local.activation.activate_local_service_config",
        activate,
    )
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)
    monkeypatch.setattr(
        forge_jobs_worker,
        "require_inherited_local_mcp_write_contract",
        lambda: expected_contract,
    )
    monkeypatch.setattr(
        forge_jobs_worker,
        "runtime_write_contract_fingerprint",
        lambda: expected_contract,
    )
    monkeypatch.setenv("FORGE_DOCS_SERVICE_BEARER", "bounded-writer")
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "127.0.0.1:50151")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_RUNTIME_STATE", "/runtime/state.json")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_LEASE_ID", "lease-1")
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.run_doc_embedding_loop",
        lambda **_kwargs: asyncio.sleep(0),
    )

    forge_jobs_worker.run_local_forge_jobs_worker(once=True, poll_seconds=0.5)

    assert activated == ["forge"]
    assert calls == [(True, 0.5, expected_contract)]


def test_local_jobs_worker_rejects_a_contractless_process_before_activation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_jobs_worker
    from contextunity.forge.mcp.write_contract import (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
        McpWriteContractUnavailableError,
    )

    for name in (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        "contextunity.cli.local.activation.activate_local_service_config",
        lambda _service: pytest.fail("activation must not run without a worker contract"),
    )

    with pytest.raises(McpWriteContractUnavailableError):
        forge_jobs_worker.run_local_forge_jobs_worker(once=True)


def test_local_jobs_worker_guard_detects_loaded_source_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_jobs_worker

    expected_contract = f"sha256:{'a' * 64}"
    fingerprints = iter((expected_contract, f"sha256:{'b' * 64}"))
    monkeypatch.setattr(
        forge_jobs_worker,
        "require_inherited_local_mcp_write_contract",
        lambda: expected_contract,
    )
    monkeypatch.setattr(
        forge_jobs_worker,
        "runtime_write_contract_fingerprint",
        lambda: next(fingerprints),
    )
    guard = forge_jobs_worker.LocalForgeJobsWorkerGuard(
        expected_contract,
        check_interval_seconds=0,
    )

    assert guard() is True
    assert guard() is False


def test_local_jobs_worker_subprocess_fails_fast_without_inherited_contract() -> None:
    from contextunity.forge.mcp.write_contract import (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
    )

    env = os.environ.copy()
    for name in (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
    ):
        env.pop(name, None)

    completed = subprocess.run(
        [sys.executable, "-m", "contextunity.cli.local.forge_jobs_worker"],
        env=env,
        capture_output=True,
        check=False,
        timeout=10,
    )

    assert completed.returncode != 0
    assert b"RuntimeWarning" not in completed.stderr


@pytest.mark.asyncio
async def test_embedding_worker_rejects_missing_bearer_without_runtime_warning(
    monkeypatch: pytest.MonkeyPatch,
    recwarn: pytest.WarningsRecorder,
) -> None:
    from contextunity.cli.local import forge_jobs_worker
    from contextunity.core.exceptions import ConfigurationError

    expected_contract = f"sha256:{'a' * 64}"
    worker_started = False

    async def run_worker(**_kwargs: object) -> None:
        nonlocal worker_started
        worker_started = True

    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "127.0.0.1:50151")
    monkeypatch.delenv("FORGE_DOCS_SERVICE_BEARER", raising=False)
    monkeypatch.setattr(forge_jobs_worker, "require_inherited_local_mcp_write_contract", lambda: expected_contract)
    monkeypatch.setattr(forge_jobs_worker, "LocalForgeJobsWorkerGuard", lambda _contract: lambda: True)
    monkeypatch.setattr("contextunity.cli.local.activation.activate_local_service_config", lambda _service: None)
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)

    with pytest.raises(ConfigurationError, match="bounded service configuration"):
        await forge_jobs_worker._run_local_forge_jobs_worker(
            once=False,
            poll_seconds=1.0,
            readiness=forge_jobs_worker._ReadinessReporter(),
        )

    assert worker_started is False
    assert not [warning for warning in recwarn if issubclass(warning.category, RuntimeWarning)]


@pytest.mark.asyncio
async def test_local_jobs_worker_runs_embeddings_in_its_sanitized_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_jobs_worker

    expected_contract = f"sha256:{'a' * 64}"
    calls: list[tuple[str, object]] = []

    async def run_worker(**kwargs: object) -> None:
        calls.append(("jobs", kwargs["worker_contract"]))
        readiness = kwargs["readiness"]
        on_active = kwargs["on_active"]
        assert callable(readiness)
        assert callable(on_active)
        readiness("active")
        on_active()

    async def run_embeddings(**kwargs: object) -> None:
        calls.append(("embeddings", kwargs))

    monkeypatch.setenv("FORGE_DOCS_SERVICE_BEARER", "bounded-writer")
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "127.0.0.1:50151")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_RUNTIME_STATE", "/runtime/state.json")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_LEASE_ID", "lease-1")
    monkeypatch.setattr(forge_jobs_worker, "require_inherited_local_mcp_write_contract", lambda: expected_contract)
    monkeypatch.setattr(forge_jobs_worker, "LocalForgeJobsWorkerGuard", lambda _contract: lambda: True)
    monkeypatch.setattr("contextunity.cli.local.activation.activate_local_service_config", lambda _service: None)
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)
    monkeypatch.setattr("contextunity.cli.local.doc_embeddings.run_doc_embedding_loop", run_embeddings)

    await forge_jobs_worker._run_local_forge_jobs_worker(
        once=False,
        poll_seconds=1.0,
        readiness=forge_jobs_worker._ReadinessReporter(),
    )

    assert calls[0] == ("jobs", expected_contract)
    assert calls[1][0] == "embeddings"
    embedding_kwargs = calls[1][1]
    assert isinstance(embedding_kwargs, dict)
    assert embedding_kwargs["brain_url"] == "127.0.0.1:50151"
    assert embedding_kwargs["service_bearer"] == "bounded-writer"
    assert embedding_kwargs["write_contract_context"].lease_id == "lease-1"


def test_stdio_launcher_terminates_and_reaps_owned_docs_worker_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp

    events: list[str] = []
    monkeypatch.setattr(
        mcp.os,
        "killpg",
        lambda pid, sig: events.append(f"killpg:{pid}:{sig.name}"),
    )

    class WorkerProcess:
        pid = 42

        def poll(self) -> int | None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            events.append(f"wait:{timeout}")
            return 0

    mcp._terminate_docs_worker(WorkerProcess())

    assert events == ["killpg:42:SIGTERM", "wait:5"]


def test_stdio_launcher_reports_worker_that_survives_escalation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp

    events: list[str] = []
    monkeypatch.setattr(
        mcp.os,
        "killpg",
        lambda pid, sig: events.append(f"killpg:{pid}:{sig.name}"),
    )

    class StuckWorkerProcess:
        pid = 43

        def poll(self) -> int | None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            events.append(f"wait:{timeout}")
            raise subprocess.TimeoutExpired("forge docs worker", timeout)

    with pytest.raises(RuntimeError, match="still running"):
        mcp._terminate_docs_worker(StuckWorkerProcess())

    assert events == [
        "killpg:43:SIGTERM",
        "wait:5",
        "killpg:43:SIGKILL",
        "wait:2",
    ]
