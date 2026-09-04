"""Operator config/credentials path resolution and multi-profile storage."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.authz import resolve_token_tenant
from contextunity.core.config.paths import (
    resolve_config_dir,
    resolve_credentials_path,
    resolve_operator_profile,
)
from contextunity.core.exceptions import SecurityError
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    KIND_LOCAL_SCOPED,
    KIND_SHIELD_SESSION,
    TARGET_LOCAL,
    CredentialProfile,
    has_active_local_operator_credentials,
    load_profile,
    load_profile_token,
    save_profile,
)
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import verify_token_string

pytestmark = pytest.mark.unit

_CONFIG_DIR_ENV_KEYS = ("CU_CONFIG_DIR", "CONTEXTUNITY_CONFIG_DIR")


def _clear_config_dir_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in _CONFIG_DIR_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


@pytest.mark.parametrize("env_key", _CONFIG_DIR_ENV_KEYS)
def test_resolve_config_dir_from_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    env_key: str,
) -> None:
    cfg_dir = tmp_path / "state"
    cfg_dir.mkdir()
    monkeypatch.chdir(tmp_path)
    _clear_config_dir_env(monkeypatch)
    monkeypatch.setenv(env_key, str(cfg_dir))
    assert resolve_config_dir() == cfg_dir


def test_resolve_config_dir_falls_back_to_existing_project_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_dir = tmp_path / ".contextunity"
    project_dir.mkdir()
    monkeypatch.chdir(tmp_path)
    _clear_config_dir_env(monkeypatch)
    assert resolve_config_dir() == project_dir


@pytest.mark.parametrize(
    "explicit",
    [False, True],
    ids=["default_credentials_json", "explicit_env"],
)
def test_resolve_credentials_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    explicit: bool,
) -> None:
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setenv("CU_CONFIG_DIR", str(cfg_dir))
    if explicit:
        explicit_path = tmp_path / "ops.json"
        monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(explicit_path))
        assert resolve_credentials_path() == explicit_path
        return
    monkeypatch.delenv("CU_OPERATOR_CREDENTIALS", raising=False)
    assert resolve_credentials_path() == cfg_dir / "credentials.json"


@pytest.mark.parametrize(
    ("cu_profile", "cu_operator_profile", "expected"),
    [
        (None, None, "local"),
        ("legacy", None, "legacy"),
        ("legacy", "remote", "remote"),
    ],
    ids=["default_local", "cu_profile", "operator_profile_wins"],
)
def test_resolve_operator_profile(
    monkeypatch: pytest.MonkeyPatch,
    cu_profile: str | None,
    cu_operator_profile: str | None,
    expected: str,
) -> None:
    if cu_profile is None:
        monkeypatch.delenv("CU_PROFILE", raising=False)
    else:
        monkeypatch.setenv("CU_PROFILE", cu_profile)
    if cu_operator_profile is None:
        monkeypatch.delenv("CU_OPERATOR_PROFILE", raising=False)
    else:
        monkeypatch.setenv("CU_OPERATOR_PROFILE", cu_operator_profile)
    assert resolve_operator_profile() == expected


def test_multi_profile_storage_and_cu_operator_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cred_path = tmp_path / "credentials.json"
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(cred_path))

    platform: CredentialProfile = {
        "token": "local-token",
        "kind": KIND_LOCAL_PLATFORM_ADMIN,
        "target": TARGET_LOCAL,
        "project_id": "ctx",
        "exp_unix": 9999999999.0,
        "minted_at": "2026-06-12T00:00:00Z",
    }
    scoped_bearer, _, scoped_expiry = mint_local_operator_token(
        platform_secret="operator-paths-secret",
        allowed_tenants=("demo",),
    )
    scoped: CredentialProfile = {
        "token": scoped_bearer,
        "kind": KIND_LOCAL_SCOPED,
        "target": TARGET_LOCAL,
        "project_id": "ctx",
        "exp_unix": scoped_expiry,
        "minted_at": "2026-06-12T00:00:00Z",
        "allowed_tenants": ["demo"],
    }
    save_profile("local-platform", platform)
    save_profile("tenant-demo", scoped)

    assert load_profile_token("local-platform") == "local-token"
    assert load_profile_token("tenant-demo") == scoped_bearer

    monkeypatch.setenv("CU_OPERATOR_PROFILE", "tenant-demo")
    assert load_profile_token() == scoped_bearer
    assert has_active_local_operator_credentials("local-platform") is True
    assert has_active_local_operator_credentials("tenant-demo") is True

    persisted = load_profile("tenant-demo")
    assert persisted is not None
    assert persisted.get("allowed_tenants") == ["demo"]
    verified = verify_token_string(persisted["token"], HmacBackend("platform", "operator-paths-secret"))
    assert verified is not None
    assert resolve_token_tenant(verified, requested_tenant_id="demo", boundary="operator profile") == "demo"
    with pytest.raises(SecurityError, match="outside token scope"):
        resolve_token_tenant(verified, requested_tenant_id="other", boundary="operator profile")


@pytest.mark.parametrize(
    ("profile_name", "profile"),
    [
        ("missing", None),
        (
            "wrong-kind",
            {
                "token": "remote-token",
                "kind": KIND_SHIELD_SESSION,
                "target": TARGET_LOCAL,
                "exp_unix": 9999999999.0,
                "minted_at": "2026-06-12T00:00:00Z",
            },
        ),
        (
            "remote-target",
            {
                "token": "remote-target-token",
                "kind": KIND_LOCAL_SCOPED,
                "target": "remote",
                "exp_unix": 9999999999.0,
                "minted_at": "2026-06-12T00:00:00Z",
            },
        ),
        (
            "expired",
            {
                "token": "expired-token",
                "kind": KIND_LOCAL_PLATFORM_ADMIN,
                "target": TARGET_LOCAL,
                "exp_unix": 0.0,
                "minted_at": "2026-06-12T00:00:00Z",
            },
        ),
    ],
    ids=["missing", "wrong_kind", "remote_target", "expired"],
)
def test_has_active_local_operator_credentials_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    profile_name: str,
    profile: CredentialProfile | None,
) -> None:
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "credentials.json"))
    if profile is not None:
        save_profile(profile_name, profile)

    assert has_active_local_operator_credentials(profile_name) is False
