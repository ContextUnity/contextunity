"""Local up credentials gate."""

from __future__ import annotations

from pathlib import Path

import pytest
import typer
from contextunity.cli.local.credentials_gate import ensure_local_operator_credentials
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    TARGET_LOCAL,
    save_profile,
)


@pytest.fixture
def credentials_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "credentials.json"
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(path))
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    return path


def test_local_up_gate_missing_credentials(credentials_path: Path) -> None:
    with pytest.raises(typer.Exit) as exc:
        ensure_local_operator_credentials()
    assert exc.value.exit_code == 1


def test_local_up_gate_accepts_active_local_profile(
    credentials_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer, _, exp = mint_local_operator_token(
        project_id="test-project",
        project_secret="test-secret-for-cli-auth",
    )
    save_profile(
        "local",
        {
            "token": bearer,
            "kind": KIND_LOCAL_PLATFORM_ADMIN,
            "target": TARGET_LOCAL,
            "project_id": "test-project",
            "exp_unix": exp,
            "minted_at": "2026-06-12T00:00:00Z",
        },
    )
    monkeypatch.setenv("CU_PROJECT_SECRET", "test-secret-for-cli-auth")
    ensure_local_operator_credentials(profile="local")


def test_local_up_gate_accepts_cu_token_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_TOKEN", "override-token")
    ensure_local_operator_credentials()
