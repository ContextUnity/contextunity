"""HTTP smoke: dashboard renders when CU_FORGE_BOOTSTRAP_BEARER is set."""

from __future__ import annotations

import pytest
from contextunity.core.discovery import register_project
from contextunity.core.discovery.store import (
    InMemoryProjectStore,
    set_project_store,
)
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.signing import reset_signing_backend
from starlette.testclient import TestClient

from contextunity.forge.app import app
from contextunity.forge.config import reset_config


def test_dashboard_index_with_bootstrap_bearer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "contextunity.core.config.factory._load_dotenv_chain",
        lambda **_kwargs: None,
    )
    bearer, _, _ = mint_local_operator_token(
        project_id="contextforge",
        project_secret="test-hmac-secret-for-forge-local",
    )
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", bearer)

    set_project_store(InMemoryProjectStore())
    assert register_project(
        "contextforge",
        project_secret="test-hmac-secret-for-forge-local",
    )
    reset_config()
    reset_signing_backend()

    http = TestClient(app)
    for path in ("/", "/traces/"):
        resp = http.get(path, headers={"Accept": "text/html"}, follow_redirects=False)
        assert resp.status_code != 401, path
        assert "Authentication required" not in resp.text
