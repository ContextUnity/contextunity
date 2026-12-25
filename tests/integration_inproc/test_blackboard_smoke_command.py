"""`contextunity local blackboard-smoke` — real end-to-end proof.

This proves the `local blackboard-smoke` command through the real SDK/gRPC
path: a real in-process Brain server (permission interceptor included), a
real signed local operator token, real `CliRunner` invocation of the actual
Typer command — no mocks.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from contextunity.brain.core.config.main import BrainConfig
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.config.models import RedisConfig, SharedSecurityConfig
from typer.testing import CliRunner

from tests.integration_inproc.brain.harness import BrainHarness
from tests.integration_inproc.threaded_server import serve_in_thread

runner = CliRunner()
pytestmark = pytest.mark.inproc
_SECRET = "cli-smoke-secret"


def _smoke_brain(storage: SqliteBrainStore) -> BrainHarness:
    """A Brain whose interceptor verifies against the smoke platform secret."""
    config = BrainConfig(
        local_mode=True,
        redis=RedisConfig(enabled=False),
        security=SharedSecurityConfig(platform_secret=_SECRET),
    )
    return BrainHarness(config=config, storage=storage)


@asynccontextmanager
async def _serve_brain(db_path: Path) -> AsyncGenerator[str]:
    async with _smoke_brain(SqliteBrainStore(db_path=str(db_path), vector_dim=8)) as harness:
        yield harness.address


@pytest.fixture
def brain_grpc_addr(tmp_path: Path, signed_local_token: str) -> Generator[str]:
    """A real in-process Brain gRPC server on its own background thread.

    `contextunity local blackboard-smoke` is a synchronous Typer command that runs
    ``asyncio.run(...)`` internally, so the server cannot live on pytest's loop.
    """
    _ = signed_local_token
    with serve_in_thread(lambda: _serve_brain(tmp_path / "cli-smoke.sqlite3")) as address:
        yield address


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
