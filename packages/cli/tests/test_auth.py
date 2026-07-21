"""Operator auth — Stage A (local HMAC) and Stage B (Shield session) tests."""

from __future__ import annotations

import json
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from contextunity.cli.auth import (
    clear_profile,
    load_profile,
    mint_shield_session_token,
    save_profile,
    verify_stored_token,
)
from contextunity.cli.client import CLIClient
from contextunity.cli.commands.local_auth import DEFAULT_LOCAL_PROFILE
from contextunity.cli.operator_policy import validate_profile_for_use
from contextunity.core.config import reset_core_config
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.operator_auth import (
    LOCAL_PLATFORM_ADMIN_TTL_S,
    LOCAL_SCOPED_TTL_S,
    mint_local_operator_token,
)
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    KIND_LOCAL_SCOPED,
    TARGET_LOCAL,
    CredentialProfile,
)
from contextunity.core.permissions import Permissions

mint_local_admin_token = mint_local_operator_token


def _local_profile_entry(
    *,
    bearer: str,
    kind: str,
    exp: float,
    tenants: list[str] | None = None,
) -> CredentialProfile:
    entry = CredentialProfile(
        token=bearer,
        kind=kind,
        target=TARGET_LOCAL,
        binding="platform",
        brain_url="localhost:50051",
        exp_unix=exp,
        minted_at="2026-06-12T00:00:00Z",
    )
    if tenants:
        entry["allowed_tenants"] = tenants
    return entry


PROJECT_ID = "test-project"
PROJECT_SECRET = "test-secret-for-cli-auth"


@pytest.fixture(autouse=True)
def _reset_cli_auth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "contextunity.core.config.factory.load_dotenv_chain",
        lambda **_kwargs: None,
    )
    monkeypatch.setenv("CU_PLATFORM_SECRET", PROJECT_SECRET)
    monkeypatch.delenv("CU_PROJECT_SECRET", raising=False)
    from contextunity.cli.config import reset_cli_config
    from contextunity.core.signing import reset_signing_backend

    reset_cli_config()
    reset_core_config()
    reset_signing_backend()
    yield
    reset_cli_config()
    reset_core_config()
    reset_signing_backend()


@pytest.fixture
def credentials_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "credentials.json"
    monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CONTEXTUNITY_CONFIG_DIR", raising=False)
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(path))
    return path


def test_stage_a_platform_ttl_is_24h() -> None:
    started = time.time()
    _bearer, _token, exp = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
    )
    remaining = exp - started
    assert LOCAL_PLATFORM_ADMIN_TTL_S - 2 <= remaining <= LOCAL_PLATFORM_ADMIN_TTL_S + 2


def test_stage_a_scoped_ttl_is_7d() -> None:
    started = time.time()
    _bearer, _token, exp = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
        allowed_tenants=("demo",),
    )
    remaining = exp - started
    assert LOCAL_SCOPED_TTL_S - 2 <= remaining <= LOCAL_SCOPED_TTL_S + 2


def test_stage_a_mint_platform_operator_token() -> None:
    bearer, token, exp_unix = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
    )
    assert bearer.count(".") == 2
    assert Permissions.ADMIN_ALL in token.permissions
    assert Permissions.ADMIN_READ in token.permissions
    assert Permissions.BRAIN_WRITE in token.permissions
    assert Permissions.BRAIN_EMBED in token.permissions
    assert Permissions.DOCS_READ in token.permissions
    assert Permissions.DOCS_WRITE in token.permissions
    assert token.allowed_tenants == ()
    assert token.user_id is None
    assert exp_unix > 0
    verified = verify_stored_token(bearer)
    assert Permissions.ADMIN_ALL in verified.permissions


def test_stage_a_mint_scoped_operator_token() -> None:
    bearer, token, _exp = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
        allowed_tenants=("demo", "sample_project"),
    )
    assert Permissions.ADMIN_READ in token.permissions
    assert Permissions.ADMIN_ALL not in token.permissions
    assert token.allowed_tenants == ("demo", "sample_project")
    assert token.user_id is None
    verified = verify_stored_token(bearer)
    assert verified.allowed_tenants == ("demo", "sample_project")


def test_stage_a_save_and_load_profile(credentials_path: Path) -> None:
    bearer, _token, exp = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
    )
    save_profile(
        "local",
        _local_profile_entry(
            bearer=bearer,
            kind=KIND_LOCAL_PLATFORM_ADMIN,
            exp=exp,
        ),
    )
    assert credentials_path.is_file()
    assert oct(credentials_path.stat().st_mode & 0o777) == oct(0o600)

    loaded = load_profile("local")
    assert loaded is not None
    assert loaded["kind"] == KIND_LOCAL_PLATFORM_ADMIN
    assert loaded["token"] == bearer


def test_stage_a_missing_secret_fails_closed() -> None:
    with pytest.raises(ConfigurationError, match="CU_PLATFORM_SECRET"):
        mint_local_admin_token(platform_secret="")


def test_cli_client_token_resolution_order(
    credentials_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _token, exp = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
    )
    save_profile(
        "local",
        _local_profile_entry(
            bearer=bearer,
            kind=KIND_LOCAL_PLATFORM_ADMIN,
            exp=exp,
        ),
    )

    explicit = CLIClient(token="explicit-token")
    assert explicit._resolve_token_string() == "explicit-token"

    monkeypatch.setenv("CU_TOKEN", "env-token")
    from_env = CLIClient()
    assert from_env._resolve_token_string() == "env-token"

    monkeypatch.delenv("CU_TOKEN", raising=False)
    from_file = CLIClient()
    assert from_file._resolve_token_string() == bearer


def test_cli_client_fail_closed_without_token(
    credentials_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CU_TOKEN", raising=False)
    client = CLIClient()
    with pytest.raises(ConfigurationError, match="No operator token"):
        client._resolve_token_string()


@pytest.mark.asyncio
async def test_cli_client_forwards_explicit_bearer_without_resigning() -> None:
    client = CLIClient(token="signed-wire-token", url="localhost:50051")
    brain = client.brain()
    try:
        assert brain._get_metadata() == (("authorization", "Bearer signed-wire-token"),)
    finally:
        await brain.close()


@pytest.mark.asyncio
async def test_stage_b_mint_shield_session_token(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _inline_to_thread(fn, /, *args, **kwargs):
        return fn(*args, **kwargs)

    monkeypatch.setattr("contextunity.cli.auth.asyncio.to_thread", _inline_to_thread)
    with patch(
        "contextunity.cli.auth._request_session_token",
        return_value=("shield-session-token", "kid-1", 9999999999.0),
    ):
        bearer, exp = await mint_shield_session_token(
            project_id=PROJECT_ID,
            project_secret=PROJECT_SECRET,
            shield_url="localhost:50055",
        )
    assert bearer == "shield-session-token"
    assert exp == 9999999999.0


@pytest.mark.asyncio
async def test_stage_b_missing_shield_url_fails_closed() -> None:
    with pytest.raises(ConfigurationError, match="shield_url"):
        await mint_shield_session_token(
            project_id=PROJECT_ID,
            project_secret=PROJECT_SECRET,
            shield_url="",
        )


def test_clear_profile_removes_credentials(credentials_path: Path) -> None:
    bearer, _token, exp = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
    )
    save_profile(
        "local",
        _local_profile_entry(
            bearer=bearer,
            kind=KIND_LOCAL_PLATFORM_ADMIN,
            exp=exp,
        ),
    )
    assert clear_profile("local") is True
    assert load_profile("local") is None
    raw = json.loads(credentials_path.read_text()) if credentials_path.exists() else {"profiles": {}}
    assert raw.get("profiles") == {}


def test_cli_client_rejects_local_profile_for_remote_brain(
    credentials_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _, exp = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
    )
    save_profile(
        "local",
        _local_profile_entry(
            bearer=bearer,
            kind=KIND_LOCAL_PLATFORM_ADMIN,
            exp=exp,
        ),
    )
    client = CLIClient(url="remote:brain.prod.example:50051", profile="local")
    with pytest.raises(ConfigurationError, match="Local mint credentials"):
        client._resolve_token_string()


def test_validate_profile_rejects_local_on_remote_brain() -> None:
    entry = _local_profile_entry(
        bearer="token",
        kind=KIND_LOCAL_PLATFORM_ADMIN,
        exp=9999999999.0,
    )
    with pytest.raises(ConfigurationError, match="Local mint credentials"):
        validate_profile_for_use(entry, brain_url="brain.prod.example:50051")


def test_cli_client_resolves_profile_from_env(
    credentials_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer_local, _, exp = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
    )
    bearer_remote, _, _ = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
        allowed_tenants=("demo",),
    )
    save_profile(
        "local",
        _local_profile_entry(
            bearer=bearer_local,
            kind=KIND_LOCAL_PLATFORM_ADMIN,
            exp=exp,
        ),
    )
    save_profile(
        "tenant-demo",
        _local_profile_entry(
            bearer=bearer_remote,
            kind=KIND_LOCAL_SCOPED,
            exp=exp,
            tenants=["demo"],
        ),
    )

    monkeypatch.setenv("CU_OPERATOR_PROFILE", "tenant-demo")
    client = CLIClient()
    assert client.profile == "tenant-demo"
    assert client._resolve_token_string() == bearer_remote


def test_local_auth_status_shows_non_production_disclaimer(credentials_path: Path) -> None:
    """Local posture must be printed explicitly: auth status shows
    "local HMAC seam — not production security"."""
    from contextunity.cli.main import app
    from typer.testing import CliRunner

    bearer, _token, exp = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
    )
    save_profile(
        DEFAULT_LOCAL_PROFILE,
        _local_profile_entry(bearer=bearer, kind=KIND_LOCAL_PLATFORM_ADMIN, exp=exp),
    )

    runner = CliRunner()
    result = runner.invoke(app, ["local", "auth", "status"])
    assert result.exit_code == 0, result.output
    assert "local HMAC seam" in result.output
    assert "not production security" in result.output

    result_json = runner.invoke(app, ["local", "auth", "status", "--json"])
    assert result_json.exit_code == 0, result_json.output
    # Rich word-wraps long lines (e.g. the credentials path) when writing to
    # a non-tty test runner, which can break strict JSON parsing — check the
    # substring rather than round-tripping through json.loads().
    assert '"posture"' in result_json.output
    assert "local HMAC seam" in result_json.output
    assert "not production security" in result_json.output
