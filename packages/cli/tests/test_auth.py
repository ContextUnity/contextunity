"""Operator auth — Stage A (local HMAC) and Stage B (Shield session) tests."""

from __future__ import annotations

import time
from collections.abc import Generator
from pathlib import Path

import pytest
from contextunity.cli.auth import (
    LOCAL_EXECUTION_TOKEN_TTL_S,
    clear_profile,
    load_profile,
    mint_local_execution_bearer,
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
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound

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
def reset_cli_auth_env(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    from contextunity.core.config import factory

    def disable_dotenv_chain(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(factory, "load_dotenv_chain", disable_dotenv_chain)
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


@pytest.mark.parametrize(
    ("allowed_tenants", "expected_ttl", "expected_platform_admin"),
    [
        ((), LOCAL_PLATFORM_ADMIN_TTL_S, True),
        (("demo", "sample_project"), LOCAL_SCOPED_TTL_S, False),
    ],
)
def test_stage_a_mints_operator_token_matrix(
    allowed_tenants: tuple[str, ...],
    expected_ttl: float,
    expected_platform_admin: bool,
) -> None:
    started = time.time()
    bearer, token, exp_unix = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
        allowed_tenants=allowed_tenants or None,
    )
    remaining = exp_unix - started
    assert expected_ttl - 2 <= remaining <= expected_ttl + 2
    assert bearer.count(".") == 2
    assert Permissions.ADMIN_READ in token.permissions
    assert (Permissions.ADMIN_ALL in token.permissions) is expected_platform_admin
    if expected_platform_admin:
        assert Permissions.BRAIN_WRITE in token.permissions
        assert Permissions.BRAIN_EMBED in token.permissions
        assert Permissions.DOCS_READ in token.permissions
        assert Permissions.DOCS_WRITE in token.permissions
    assert token.allowed_tenants == allowed_tenants
    assert token.user_id is None
    assert exp_unix > 0
    verified = verify_stored_token(bearer)
    assert verified.allowed_tenants == allowed_tenants
    assert (Permissions.ADMIN_ALL in verified.permissions) is expected_platform_admin


@pytest.mark.parametrize(
    ("operator_ttl_s", "expected_ttl_s"),
    [(None, LOCAL_EXECUTION_TOKEN_TTL_S), (60.0, 60.0)],
    ids=["short-ttl-constant", "capped-by-operator-expiry"],
)
async def test_local_execution_bearer_is_minimal_and_verifies_on_the_router_verifier_path(
    operator_ttl_s: float | None, expected_ttl_s: float
) -> None:
    from contextunity.core.auth_posture import VerifierAuthority, resolve_verified_project_binding
    from contextunity.core.security.backend_resolver import build_verifier_backend
    from contextunity.core.token_utils import verify_token_string

    started = time.time()
    _bearer, operator_token, operator_exp = mint_local_operator_token(
        platform_secret=PROJECT_SECRET, ttl_s=operator_ttl_s
    )

    bearer = mint_local_execution_bearer(
        operator_token, HmacBackend("platform", PROJECT_SECRET), project_id="demo-project", tenant_id="demo"
    )

    backend = await build_verifier_backend(bearer, shield_url="", service_name="Router", allow_local_platform_hmac=True)
    assert backend is not None
    token = verify_token_string(bearer, backend)
    assert token is not None
    binding = resolve_verified_project_binding(
        token,
        authority=VerifierAuthority.PLATFORM_HMAC,
        verifier_project_id=bearer.split(":", 1)[0],
        allow_legacy_project=False,
    )
    assert binding == ProjectBound("demo-project")
    assert sorted(token.permissions) == [
        "privacy:anonymize",
        "privacy:check_pii",
        "privacy:deanonymize",
        "router:execute",
        "trace:write",
    ]
    assert token.allowed_tenants == ("demo",)
    assert token.user_id == "local:operator"
    assert token.agent_id == "cli:operator"
    assert token.exp_unix is not None
    assert token.exp_unix <= operator_exp
    assert expected_ttl_s - 2 <= token.exp_unix - started <= expected_ttl_s + 1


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


@pytest.mark.parametrize(
    ("source", "expected_tenant"),
    [("explicit", "explicit"), ("environment", "environment"), ("profile", "profile")],
)
def test_cli_client_resolves_verified_token_source_matrix(
    credentials_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    expected_tenant: str,
) -> None:
    profile_bearer, _token, exp = mint_local_admin_token(
        platform_secret=PROJECT_SECRET,
        allowed_tenants=("profile",),
    )
    save_profile(
        "local",
        _local_profile_entry(
            bearer=profile_bearer,
            kind=KIND_LOCAL_PLATFORM_ADMIN,
            exp=exp,
            tenants=["profile"],
        ),
    )
    if source == "explicit":
        bearer, _token, _exp = mint_local_admin_token(
            platform_secret=PROJECT_SECRET,
            allowed_tenants=(expected_tenant,),
        )
        env_bearer, _token, _exp = mint_local_admin_token(
            platform_secret=PROJECT_SECRET,
            allowed_tenants=("environment",),
        )
        monkeypatch.setenv("CU_TOKEN", env_bearer)
        client = CLIClient(token=bearer)
    elif source == "environment":
        bearer, _token, _exp = mint_local_admin_token(
            platform_secret=PROJECT_SECRET,
            allowed_tenants=(expected_tenant,),
        )
        monkeypatch.setenv("CU_TOKEN", bearer)
        client = CLIClient()
    else:
        client = CLIClient()

    assert client.resolve_token().allowed_tenants == (expected_tenant,)


def test_cli_client_public_token_resolution_fails_closed_without_token(
    credentials_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CU_TOKEN", raising=False)
    client = CLIClient()
    with pytest.raises(ConfigurationError, match="No operator token"):
        client.resolve_token()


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
    assert not credentials_path.exists()


def test_cli_client_public_token_resolution_rejects_local_profile_for_remote_brain(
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
        client.resolve_token()


def test_validate_profile_rejects_local_on_remote_brain() -> None:
    entry = _local_profile_entry(
        bearer="token",
        kind=KIND_LOCAL_PLATFORM_ADMIN,
        exp=9999999999.0,
    )
    with pytest.raises(ConfigurationError, match="Local mint credentials"):
        validate_profile_for_use(entry, brain_url="brain.prod.example:50051")


def test_cli_client_public_token_resolution_uses_profile_from_env(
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
    assert client.resolve_token().allowed_tenants == ("demo",)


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
