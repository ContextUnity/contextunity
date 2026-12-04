"""`contextunity local blackboard-smoke` — real end-to-end proof.

This proves the `local blackboard-smoke` command through the real SDK/gRPC
path: a real in-process Brain server (permission interceptor included), a
real signed local operator token, real `CliRunner` invocation of the actual
Typer command — no mocks.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Generator
from pathlib import Path

import pytest
from typer.testing import CliRunner

runner = CliRunner()
pytestmark = pytest.mark.inproc
_SECRET = "cli-smoke-secret"


@pytest.fixture
def brain_grpc_addr(tmp_path: Path, signed_local_token: str) -> Generator[str, None, None]:
    """A real in-process Brain gRPC server on its own background thread.

    `contextunity local blackboard-smoke` is a synchronous Typer command
    that runs ``asyncio.run(...)`` internally (Click commands can't be
    async). A pytest-asyncio fixture would put the server on *pytest's*
    event loop, and ``CliRunner.invoke()`` calling into that
    ``asyncio.run()`` needs a loop of its own — nesting the two caused a
    silent hang during development (Python 3.13.12 `asyncio.run()` blocked
    indefinitely). A dedicated background thread with its own event loop sidesteps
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
                            security=SharedSecurityConfig(platform_secret=_SECRET),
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
    """Local no-Shield platform root for the in-process Brain, with no ambient signing backend.

    A plain ``contextunity`` CLI process has no signing backend installed; the
    command itself must be admitted to the ``CU_PLATFORM_SECRET`` root.
    The in-process server receives an explicit ``BrainConfig(local_mode=True)``
    through its public interceptor constructor.
    """
    from contextunity.core.config import reset_core_config
    from contextunity.core.operator_auth import mint_local_operator_token
    from contextunity.core.signing import reset_signing_backend

    monkeypatch.setenv("CU_PLATFORM_SECRET", _SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    reset_core_config()
    reset_signing_backend()
    bearer, _token, _exp = mint_local_operator_token(platform_secret=_SECRET)
    yield bearer
    reset_signing_backend()
    reset_core_config()


@pytest.fixture
def stored_local_profile(
    brain_grpc_addr: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[None, None, None]:
    """A `local` platform-admin profile minted for the in-process Brain by the production login seam."""
    from contextunity.cli.commands.local_auth import run_local_auth_login
    from contextunity.cli.config import reset_cli_config
    from contextunity.core.config import reset_core_config
    from contextunity.core.signing import reset_signing_backend

    config_dir = tmp_path / "config"
    config_dir.mkdir()
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "credentials.json"))
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_OPERATOR_PROFILE", raising=False)
    monkeypatch.delenv("CU_PROFILE", raising=False)
    reset_cli_config()
    reset_core_config()
    _ = run_local_auth_login(profile="local")
    reset_signing_backend()
    yield
    reset_cli_config()


def test_blackboard_smoke_round_trip_succeeds_from_the_stored_local_profile(
    brain_grpc_addr: str, stored_local_profile: None
) -> None:
    from contextunity.cli.main import app

    result = runner.invoke(
        app,
        ["local", "blackboard-smoke", "--tenant", "cli_smoke", "--url", brain_grpc_addr],
    )

    assert result.exit_code == 0, result.output
    assert "Blackboard write/read round trip succeeded" in result.output
    assert "cli_smoke" in result.output


def _inject_verified_platform_bearer(monkeypatch: pytest.MonkeyPatch, bearer: str, config_dir: Path) -> None:
    del config_dir
    monkeypatch.setenv("CU_TOKEN", bearer)


def _configure_production_posture(monkeypatch: pytest.MonkeyPatch, bearer: str, config_dir: Path) -> None:
    del monkeypatch, bearer
    _ = (config_dir / "contextunity.yml").write_text("cli:\n  default_target: stack:prod\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("arrange", "expected_message"),
    [
        pytest.param(_inject_verified_platform_bearer, "unset CU_TOKEN", id="verified-platform-bearer-via-CU_TOKEN"),
        pytest.param(
            _configure_production_posture, "this configuration is production-no-shield", id="production-posture"
        ),
    ],
)
def test_blackboard_smoke_refuses_a_verified_platform_credential_outside_the_admission_rule(
    arrange: Callable[[pytest.MonkeyPatch, str, Path], None],
    expected_message: str,
    brain_grpc_addr: str,
    signed_local_token: str,
    stored_local_profile: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A bearer the loopback Brain would accept is still not re-signed without stored local provenance and posture."""
    from contextunity.cli.main import app
    from contextunity.core.exceptions import ConfigurationError
    from contextunity.core.signing import get_signing_backend

    arrange(monkeypatch, signed_local_token, tmp_path / "config")

    result = runner.invoke(
        app,
        ["local", "blackboard-smoke", "--tenant", "cli_smoke", "--url", brain_grpc_addr],
    )

    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit)
    assert expected_message in result.output
    assert "Traceback" not in result.output
    assert "round trip succeeded" not in result.output
    with pytest.raises(ConfigurationError, match="No signing backend configured"):
        _ = get_signing_backend()
