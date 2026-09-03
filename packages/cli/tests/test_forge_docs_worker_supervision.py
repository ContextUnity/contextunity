"""CLI ownership contracts for the separate Forge documentation worker."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from collections.abc import Callable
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


def test_local_jobs_worker_cancels_embeddings_when_worker_finishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_jobs_worker

    activated: list[str] = []
    expected_contract = f"sha256:{'a' * 64}"
    calls: list[tuple[bool, float, str]] = []
    embeddings_started = asyncio.Event()
    embedding_cancelled = False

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
        await embeddings_started.wait()
        calls.append((once, poll_seconds, worker_contract))

    monkeypatch.setattr(
        "contextunity.cli.local.activation.activate_local_service_config",
        activate,
    )
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)
    monkeypatch.setattr(
        forge_jobs_worker,
        "require_inherited_local_mcp_worker_contract",
        lambda: expected_contract,
    )
    monkeypatch.setattr(
        forge_jobs_worker,
        "local_mcp_forge_worker_fingerprint",
        lambda: expected_contract,
    )
    monkeypatch.setenv("FORGE_DOCS_SERVICE_BEARER", "bounded-writer")
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "127.0.0.1:50151")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_RUNTIME_STATE", "/runtime/state.json")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_LEASE_ID", "lease-1")
    from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext

    async def run_embeddings(
        *,
        brain_url: str | None = None,
        stop_requested: Callable[[], bool] | None = None,
        on_ready: Callable[[], None] | None = None,
        service_bearer: str,
        write_contract_context: LocalMcpWriteContractContext | None = None,
    ) -> None:
        nonlocal embedding_cancelled
        _ = brain_url, stop_requested, on_ready, service_bearer, write_contract_context
        embeddings_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            embedding_cancelled = True
            raise

    monkeypatch.setattr("contextunity.cli.local.doc_embeddings.run_doc_embedding_loop", run_embeddings)

    forge_jobs_worker.run_local_forge_jobs_worker(once=True, poll_seconds=0.5)

    assert activated == ["forge"]
    assert calls == [(True, 0.5, expected_contract)]
    assert embedding_cancelled is True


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

    def activation_must_not_run(_service: str) -> None:
        pytest.fail("activation must not run without a worker contract")

    monkeypatch.setattr(
        "contextunity.cli.local.activation.activate_local_service_config",
        activation_must_not_run,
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
        "require_inherited_local_mcp_worker_contract",
        lambda: expected_contract,
    )
    monkeypatch.setattr(
        forge_jobs_worker,
        "local_mcp_forge_worker_fingerprint",
        lambda: next(fingerprints),
    )
    guard = forge_jobs_worker.LocalForgeJobsWorkerGuard(
        expected_contract,
        check_interval_seconds=0,
    )

    assert guard() is True
    assert guard() is False


def test_local_mcp_child_exits_when_its_launcher_exits() -> None:
    """A detached local-MCP child terminates after its real launcher is reaped."""
    child = """
import asyncio
import os
import sys
from contextunity.cli.local.mcp_child_lifecycle import wait_for_launcher_exit
os.write(int(sys.argv[1]), b"ready")
asyncio.run(wait_for_launcher_exit(os.getppid()))
"""
    launcher = """
import os
import subprocess
import sys
read_fd, write_fd = os.pipe()
child = subprocess.Popen([sys.argv[1], "-c", sys.argv[2], str(write_fd)], pass_fds=(write_fd,))
os.close(write_fd)
if os.read(read_fd, 5) != b"ready":
    raise RuntimeError("local MCP child did not become ready")
print(child.pid, flush=True)
"""

    launcher_result = subprocess.run(
        [sys.executable, "-c", launcher, sys.executable, child],
        check=True,
        capture_output=True,
        text=True,
        timeout=5,
    )
    child_pid = int(launcher_result.stdout.strip())
    deadline = time.monotonic() + 2
    while os.path.exists(f"/proc/{child_pid}") and time.monotonic() < deadline:
        time.sleep(0.01)

    assert not os.path.exists(f"/proc/{child_pid}")
