"""`contextunity local blackboard-smoke` — real end-to-end proof.

This proves the `local blackboard-smoke` command through the real SDK/gRPC
path: a real in-process Brain server (permission interceptor included), a
real signed local operator token, real `CliRunner` invocation of the actual
Typer command — no mocks.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Generator
from pathlib import Path

import pytest
from typer.testing import CliRunner

runner = CliRunner()
pytestmark = pytest.mark.inproc


@pytest.fixture
def brain_grpc_addr(tmp_path: Path, signed_local_token: str) -> Generator[str, None, None]:
    """A real in-process Brain gRPC server on its own background thread.

    `contextunity local blackboard-smoke` is a synchronous Typer command
    that runs ``asyncio.run(...)`` internally (Click commands can't be
    async). A pytest-asyncio fixture would put the server on *pytest's*
    event loop, and ``CliRunner.invoke()`` calling into that
    ``asyncio.run()`` needs a loop of its own — nesting the two caused a
    silent hang during development (Python 3.13.12 `asyncio.run()` blocked
    indefinitely rather than raising "cannot be called from a running event
    loop"). A dedicated background thread with its own event loop sidesteps
    the conflict entirely: the CLI command's ``asyncio.run()`` gets a fresh
    loop in the *main* thread, and it talks to the server over a normal
    TCP/gRPC connection, same as it would talk to a real separate process.
    """
    _ = signed_local_token
    server_port: list[int] = []
    startup_error: list[BaseException] = []
    ready = threading.Event()
    stop_loop = threading.Event()

    def _run_server() -> None:
        import grpc
        from contextunity.brain.core.config.main import BrainConfig
        from contextunity.brain.service.brain_service import BrainService
        from contextunity.brain.service.interceptors import BrainPermissionInterceptor
        from contextunity.brain.storage.sqlite import SqliteBrainStore
        from contextunity.core import brain_pb2_grpc
        from contextunity.core.config.models import RedisConfig, SharedSecurityConfig

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def _serve() -> None:
            storage = SqliteBrainStore(db_path=str(tmp_path / "cli-smoke.sqlite3"), vector_dim=8)
            servicer = BrainService(storage=storage)
            server = grpc.aio.server(
                interceptors=[
                    BrainPermissionInterceptor(
                        shield_url="",
                        config=BrainConfig(
                            local_mode=True,
                            redis=RedisConfig(enabled=False),
                            security=SharedSecurityConfig(platform_secret="cli-smoke-secret"),
                        ),
                    )
                ]
            )
            brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            server_port.append(port)
            ready.set()
            while not stop_loop.is_set():
                await asyncio.sleep(0.05)
            await server.stop(2.0)

        try:
            loop.run_until_complete(_serve())
        except BaseException as exc:
            startup_error.append(exc)
            ready.set()
        finally:
            asyncio.set_event_loop(None)
            loop.close()

    thread = threading.Thread(target=_run_server, daemon=True)
    thread.start()
    if not ready.wait(timeout=2):
        stop_loop.set()
        thread.join(timeout=2)
        pytest.fail("Brain gRPC smoke server did not start within 2 seconds")
    if startup_error:
        raise startup_error[0]
    if not server_port:
        pytest.fail("Brain gRPC smoke server did not bind a TCP port")
    try:
        yield f"127.0.0.1:{server_port[0]}"
    finally:
        stop_loop.set()
        thread.join(timeout=2)
        assert not thread.is_alive(), "Brain gRPC smoke server did not stop within 2 seconds"


@pytest.fixture
def signed_local_token(monkeypatch: pytest.MonkeyPatch) -> Generator[str, None, None]:
    """A real, HMAC-signed local platform-admin operator token string.

    ``BrainClient._get_metadata()`` re-signs the decoded ``ContextToken`` via
    the global signing backend when forwarding it as gRPC metadata, while
    verification resolves the no-Shield root from ``CU_PLATFORM_SECRET``.
    Both paths therefore use the same configured platform root.

    The in-process server receives an explicit ``BrainConfig(local_mode=True)``
    through its public interceptor constructor, so local token revocation has
    the same no-Redis behavior as the composed local runtime without patching
    a private authorization helper.
    """
    from contextunity.core.config import reset_core_config
    from contextunity.core.operator_auth import mint_local_operator_token
    from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend

    project_id = "platform"
    secret = "cli-smoke-secret"
    monkeypatch.setenv("CU_PLATFORM_SECRET", secret)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    reset_core_config()
    from contextunity.core.config import get_core_config
    from contextunity.core.config.models import RedisConfig

    monkeypatch.setattr(get_core_config(), "local_mode", True)
    monkeypatch.setattr(get_core_config(), "redis", RedisConfig(enabled=False))
    set_signing_backend(HmacBackend(project_id, secret))
    bearer, _token, _exp = mint_local_operator_token(platform_secret=secret)
    yield bearer
    reset_signing_backend()
    reset_core_config()


def test_blackboard_smoke_round_trip_succeeds(
    brain_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.cli.main import app

    monkeypatch.setenv("CU_TOKEN", signed_local_token)

    result = runner.invoke(
        app,
        ["local", "blackboard-smoke", "--tenant", "cli_smoke", "--url", brain_grpc_addr],
    )

    assert result.exit_code == 0, result.output
    assert "Blackboard write/read round trip succeeded" in result.output
    assert "cli_smoke" in result.output
