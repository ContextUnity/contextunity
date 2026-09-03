"""Local auth readiness reuse, renewal, and fail-closed boundaries."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from contextunity.cli.local.credentials_gate import ensure_local_auth_ready
from contextunity.core.config import reset_core_config
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    TARGET_LOCAL,
    load_profile,
    save_profile,
)

SECRET = "test-secret-for-cli-auth"


@pytest.fixture(autouse=True)
def reset_config(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    from contextunity.cli.config import reset_cli_config

    monkeypatch.delenv("CU_LOCAL_MODE", raising=False)
    monkeypatch.setenv("CU_PLATFORM_SECRET", SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "localhost:50051")
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    reset_cli_config()
    reset_core_config()
    yield
    reset_cli_config()
    reset_core_config()


@pytest.fixture
def credentials_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "credentials.json"
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(path))
    return path


def test_missing_credentials_are_automatically_minted(credentials_path: Path) -> None:
    ensure_local_auth_ready()

    entry = load_profile("local")
    assert entry is not None
    assert entry.get("binding") == "platform"
    assert credentials_path.is_file()


def test_active_current_secret_profile_is_reused(credentials_path: Path) -> None:
    bearer, _, exp = mint_local_operator_token(platform_secret=SECRET)
    save_profile(
        "local",
        {
            "token": bearer,
            "kind": KIND_LOCAL_PLATFORM_ADMIN,
            "target": TARGET_LOCAL,
            "binding": "platform",
            "exp_unix": exp,
            "minted_at": "2026-06-12T00:00:00Z",
        },
    )

    ensure_local_auth_ready(profile="local")

    entry = load_profile("local")
    assert entry is not None
    assert entry["token"] == bearer


def test_expired_or_wrong_secret_profile_is_renewed(credentials_path: Path) -> None:
    stale_bearer, _, _ = mint_local_operator_token(platform_secret="old-secret", ttl_s=-1)
    save_profile(
        "local",
        {
            "token": stale_bearer,
            "kind": KIND_LOCAL_PLATFORM_ADMIN,
            "target": TARGET_LOCAL,
            "binding": "platform",
            "exp_unix": 0.0,
            "minted_at": "2026-06-12T00:00:00Z",
        },
    )

    ensure_local_auth_ready()

    entry = load_profile("local")
    assert entry is not None
    assert entry["token"] != stale_bearer


def test_remote_target_never_auto_mints(
    credentials_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.config import reset_cli_config

    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "brain.example.com:50051")
    reset_cli_config()
    reset_core_config()
    with pytest.raises(ConfigurationError, match="loopback Brain target"):
        ensure_local_auth_ready()
    assert not credentials_path.exists()


def test_operator_supplied_bearer_skips_only_local_mint(
    credentials_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The existing CLI override must not mint or write a local credential."""
    monkeypatch.setenv("CU_TOKEN", "operator-supplied-bearer")

    ensure_local_auth_ready()

    assert not credentials_path.exists()
