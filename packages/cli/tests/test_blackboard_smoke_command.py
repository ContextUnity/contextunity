"""Fast fail-closed CLI blackboard-smoke contract: every refusal is one clean diagnostic and exit 1."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import pytest
from contextunity.cli.commands.local_auth import run_local_auth_login
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    KIND_SHIELD_SESSION,
    TARGET_LOCAL,
    TARGET_REMOTE,
    clear_profile,
    save_profile,
)
from typer.testing import CliRunner

runner = CliRunner()
_SECRET = "smoke-refusal-secret"
_BRAIN_URL = "127.0.0.1:1"


@pytest.fixture
def stored_local_profile(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A real `local` platform-admin profile minted through the production login seam."""
    from contextunity.cli.config import reset_cli_config
    from contextunity.core.config import reset_core_config
    from contextunity.core.signing import reset_signing_backend

    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_OPERATOR_PROFILE", raising=False)
    monkeypatch.delenv("CU_PROFILE", raising=False)
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "credentials.json"))
    monkeypatch.setenv("CU_PLATFORM_SECRET", _SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", _BRAIN_URL)
    reset_cli_config()
    reset_core_config()
    reset_signing_backend()
    _ = run_local_auth_login(profile="local")


def _platform_bearer(*, ttl_s: float | None = None) -> tuple[str, float]:
    bearer, _token, exp = mint_local_operator_token(platform_secret=_SECRET, ttl_s=ttl_s)
    return bearer, exp


def _no_profile(_monkeypatch: pytest.MonkeyPatch) -> None:
    assert clear_profile("local")


def _expired_profile(_monkeypatch: pytest.MonkeyPatch) -> None:
    bearer, exp = _platform_bearer(ttl_s=-60)
    save_profile(
        "local",
        {
            "token": bearer,
            "kind": KIND_LOCAL_PLATFORM_ADMIN,
            "target": TARGET_LOCAL,
            "binding": "platform",
            "brain_url": _BRAIN_URL,
            "exp_unix": exp,
            "minted_at": "2026-01-01T00:00:00Z",
        },
    )


def _invalid_bearer_profile(_monkeypatch: pytest.MonkeyPatch) -> None:
    save_profile(
        "local",
        {
            "token": "not-a-signed-bearer",
            "kind": KIND_LOCAL_PLATFORM_ADMIN,
            "target": TARGET_LOCAL,
            "binding": "platform",
            "brain_url": _BRAIN_URL,
            "exp_unix": 9_999_999_999.0,
            "minted_at": "2026-01-01T00:00:00Z",
        },
    )


def _remote_profile_holding_a_platform_bearer(_monkeypatch: pytest.MonkeyPatch) -> None:
    bearer, exp = _platform_bearer()
    save_profile(
        "local",
        {
            "token": bearer,
            "kind": KIND_SHIELD_SESSION,
            "target": TARGET_REMOTE,
            "brain_url": _BRAIN_URL,
            "exp_unix": exp,
            "minted_at": "2026-01-01T00:00:00Z",
        },
    )


def _tenant_scoped_profile(_monkeypatch: pytest.MonkeyPatch) -> None:
    _ = run_local_auth_login(tenants=("cli_smoke",), profile="local")


def _injected_platform_bearer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_TOKEN", _platform_bearer()[0])


def _conflicting_hmac_roots(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_PROJECT_SECRET", "a-different-legacy-root")


def _cli_config(text: str) -> Callable[[pytest.MonkeyPatch], None]:
    def write(_monkeypatch: pytest.MonkeyPatch) -> None:
        _ = (Path(os.environ["CU_CONFIG_DIR"]) / "contextunity.yml").write_text(text, encoding="utf-8")

    return write


def _unchanged(_monkeypatch: pytest.MonkeyPatch) -> None:
    return None


@pytest.mark.parametrize(
    ("arrange", "url", "expected", "secrets"),
    [
        pytest.param(_no_profile, _BRAIN_URL, "No stored local operator profile", (), id="missing-profile"),
        pytest.param(_expired_profile, _BRAIN_URL, "expired", (), id="expired-profile"),
        pytest.param(_invalid_bearer_profile, _BRAIN_URL, "", ("not-a-signed-bearer",), id="invalid-bearer"),
        pytest.param(_injected_platform_bearer, _BRAIN_URL, "unset CU_TOKEN", (), id="verified-CU_TOKEN-bearer"),
        pytest.param(_conflicting_hmac_roots, _BRAIN_URL, "", ("a-different-legacy-root",), id="conflicting-roots"),
        pytest.param(
            _remote_profile_holding_a_platform_bearer,
            _BRAIN_URL,
            "requires a local-platform-admin profile",
            (),
            id="remote-profile-with-platform-bearer",
        ),
        pytest.param(_tenant_scoped_profile, _BRAIN_URL, "requires a local-platform-admin profile", (), id="scoped"),
        pytest.param(
            _cli_config("cli:\n  default_target: stack:prod\n"),
            _BRAIN_URL,
            "this configuration is production-no-shield",
            (),
            id="production-posture",
        ),
        pytest.param(
            _cli_config("shield:\n  enabled: true\n  url: localhost:50054\n"),
            _BRAIN_URL,
            "this configuration is local-shield",
            (),
            id="local-shield-posture",
        ),
        pytest.param(_unchanged, f"remote:{_BRAIN_URL}", "`remote:` target is not the local runtime", (), id="remote"),
        pytest.param(_unchanged, "remote:localhost:1", "`remote:` target is not the local runtime", (), id="remote-lo"),
        pytest.param(
            _unchanged,
            "operator:s3cr3t-pw@brain.prod.example:50051?token=t0ken-q",
            "cannot be used against a remote Brain endpoint",
            ("s3cr3t-pw", "t0ken-q"),
            id="remote-url-with-credentials",
        ),
        pytest.param(
            _unchanged,
            "localhost:2?token=t0ken-q",
            "Credential audience mismatch",
            ("t0ken-q",),
            id="audience-mismatch-with-query-credential",
        ),
    ],
)
def test_blackboard_smoke_refuses_with_one_clean_diagnostic_and_installs_no_signer(
    arrange: Callable[[pytest.MonkeyPatch], None],
    url: str,
    expected: str,
    secrets: tuple[str, ...],
    stored_local_profile: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.main import app
    from contextunity.core.signing import get_signing_backend

    arrange(monkeypatch)

    result = runner.invoke(app, ["local", "blackboard-smoke", "--tenant", "cli_smoke", "--url", url])

    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert "Cannot scope a local operator token for the smoke" in result.output
    assert expected in result.output
    assert "Traceback" not in result.output
    for secret in secrets:
        assert secret not in result.output
    with pytest.raises(ConfigurationError, match="No signing backend configured"):
        _ = get_signing_backend()
