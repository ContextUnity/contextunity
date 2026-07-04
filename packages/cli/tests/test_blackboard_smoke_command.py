"""`contextunity local blackboard-smoke` — real end-to-end proof.

Milestone 12 (CLI bootstrap and local supervisor, CP-1b): phase-01 §1.10's
Done criteria explicitly names a Blackboard write/read smoke command as part
of the CLI bootstrap surface — none existed anywhere in the CLI package
before this milestone (confirmed by grep). This proves the new
`local blackboard-smoke` command through the real SDK/gRPC path: a real
in-process Brain server (permission interceptor included), a real signed
local operator token, real `CliRunner` invocation of the actual Typer command
— no mocks.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Iterator

import pytest
from typer.testing import CliRunner

runner = CliRunner()


async def _async_false(self: object, token: object) -> bool:
    return False


@pytest.fixture
def brain_grpc_addr(tmp_path) -> Iterator[str]:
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
    server_port: list[int] = []
    ready = threading.Event()
    stop_loop = threading.Event()

    def _run_server() -> None:
        import grpc
        from contextunity.brain.service.brain_service import BrainService
        from contextunity.brain.service.interceptors import BrainPermissionInterceptor
        from contextunity.brain.storage.sqlite import SqliteVecStorageBackend
        from contextunity.core import brain_pb2_grpc

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def _serve() -> None:
            storage = SqliteVecStorageBackend(db_path=str(tmp_path / "cli-smoke.sqlite3"), vector_dim=8)
            servicer = BrainService(storage=storage)
            server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="")])
            brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            server_port.append(port)
            ready.set()
            while not stop_loop.is_set():
                await asyncio.sleep(0.05)
            await server.stop(2.0)

        loop.run_until_complete(_serve())

    thread = threading.Thread(target=_run_server, daemon=True)
    thread.start()
    ready.wait(timeout=10)
    try:
        yield f"127.0.0.1:{server_port[0]}"
    finally:
        stop_loop.set()
        thread.join(timeout=10)


@pytest.fixture
def signed_local_token(monkeypatch: pytest.MonkeyPatch) -> str:
    """A real, HMAC-signed local platform-admin operator token string.

    ``BrainClient._get_metadata()`` re-signs the decoded ``ContextToken`` via
    the *global* signing backend when forwarding it as gRPC metadata (as
    opposed to verification, which resolves the secret straight from
    ``CU_PROJECT_SECRET`` independently) — so both need to be configured for
    a CLI command that mints/verifies a token and then makes a real Brain
    call with it.

    Also disables Brain's revocation check: ``mint_local_operator_token``
    mints a token carrying a ``revocation_id``, and the interceptor fails
    closed (denies) if the Redis revocation store isn't reachable — the
    interceptor resolves ``config.local_mode`` from ``get_core_config()`` at
    *request* time in the server's own thread, which isn't reliably
    observable from a `monkeypatch.setenv()` issued in the test/fixture
    thread. `tests/integration_inproc/conftest.py`'s ``inproc_auth_env``
    sidesteps the identical problem the same way: patch the check itself.
    """
    from contextunity.core.config import reset_core_config
    from contextunity.core.operator_auth import mint_local_operator_token
    from contextunity.core.security.interceptors import ServicePermissionInterceptor
    from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend

    project_id = "contextunity-local"
    secret = "cli-smoke-secret"
    monkeypatch.setenv("CU_PROJECT_SECRET", secret)
    monkeypatch.setattr(ServicePermissionInterceptor, "_is_token_revoked", _async_false, raising=True)
    reset_core_config()
    set_signing_backend(HmacBackend(project_id, secret))
    bearer, _token, _exp = mint_local_operator_token(project_id=project_id, project_secret=secret)
    yield bearer
    reset_signing_backend()
    reset_core_config()


def test_blackboard_smoke_round_trip_succeeds(
    brain_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch
):
    from contextunity.cli.main import app

    monkeypatch.setenv("CU_TOKEN", signed_local_token)

    result = runner.invoke(
        app,
        ["local", "blackboard-smoke", "--tenant", "cli_smoke", "--url", brain_grpc_addr],
    )

    assert result.exit_code == 0, result.output
    assert "Blackboard write/read round trip succeeded" in result.output
    assert "cli_smoke" in result.output


def test_blackboard_smoke_fails_closed_without_token(brain_grpc_addr: str, monkeypatch: pytest.MonkeyPatch, tmp_path):
    from contextunity.cli.main import app

    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CONTEXTUNITY_CONFIG_DIR", raising=False)
    # No stored credential either — point at an empty file so this negative
    # test can't accidentally pass because a real local dev profile exists
    # on the machine running it.
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "no-credentials.json"))

    result = runner.invoke(
        app,
        ["local", "blackboard-smoke", "--tenant", "cli_smoke", "--url", brain_grpc_addr],
    )

    assert result.exit_code != 0
