"""Forge HTTP auth — operator bearer bootstrap and login."""

from __future__ import annotations

import base64
import json

import pytest
from contextunity.core.discovery import register_project
from contextunity.core.discovery.store import (
    InMemoryProjectStore,
    reset_project_store,
    set_project_store,
)
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.signing import reset_signing_backend
from starlette.testclient import TestClient

from contextunity.forge.app import app
from contextunity.forge.config import ForgeConfig, reset_config, validate_http_runtime_security

FORGE_PROJECT = "contextforge"
TEST_SECRET = "test-hmac-secret-for-forge-local"


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def _reset_forge_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "contextunity.core.config.factory._load_dotenv_chain",
        lambda **_kwargs: None,
    )
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    set_project_store(InMemoryProjectStore())
    assert register_project(FORGE_PROJECT, project_secret=TEST_SECRET)
    reset_config()
    reset_signing_backend()
    yield
    reset_project_store()
    reset_config()
    reset_signing_backend()


def _mint_bearer() -> str:
    bearer, _, _exp = mint_local_operator_token(
        project_id=FORGE_PROJECT,
        project_secret=TEST_SECRET,
    )
    return bearer


def _forge_unsigned_bearer() -> str:
    payload = {
        "token_id": "forged",
        "permissions": ["admin:all"],
        "allowed_tenants": ["tenant_a"],
    }
    raw = json.dumps(payload, sort_keys=True).encode()
    encoded = base64.b64encode(raw).decode()
    return f"kid.{encoded}.signature"


def test_bootstrap_bearer_auto_session(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    bearer = _mint_bearer()
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", bearer)
    resp = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert resp.status_code != 401
    assert "Authentication required" not in resp.text


def test_bootstrap_bearer_uses_local_project_secret_without_discovery(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    bearer = _mint_bearer()
    set_project_store(InMemoryProjectStore())
    monkeypatch.setenv("CU_LOCAL_MODE", "1")
    monkeypatch.setenv("CU_PROJECT_SECRET", TEST_SECRET)
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", bearer)
    reset_config()

    resp = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)

    assert resp.status_code != 401
    assert "Authentication required" not in resp.text


def test_without_bearer_requires_login(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    reset_config()
    resp = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"].startswith("/login/")


def test_unauthenticated_api_returns_json_401(client: TestClient) -> None:
    resp = client.get("/api/chart-data/", headers={"Accept": "application/json"})
    assert resp.status_code == 401
    assert resp.json()["code"] == "UNAUTHENTICATED"


def test_login_page_is_public(client: TestClient) -> None:
    resp = client.get("/login/", follow_redirects=False)
    assert resp.status_code == 200
    assert "Sign in" in resp.text


def test_paste_token_login(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    bearer = _mint_bearer()
    login = client.post(
        "/login/",
        data={"token": bearer, "next": "/"},
        follow_redirects=True,
    )
    assert login.status_code != 401
    home = client.get("/", headers={"Accept": "text/html"})
    assert home.status_code != 401


def test_paste_token_rejects_invalid(client: TestClient) -> None:
    resp = client.post("/login/", data={"token": "not-a-token", "next": "/"})
    assert resp.status_code == 401
    assert "Invalid" in resp.text


def test_paste_token_rejects_unsigned_admin_payload(client: TestClient) -> None:
    resp = client.post("/login/", data={"token": _forge_unsigned_bearer(), "next": "/"})
    assert resp.status_code == 401
    assert "Invalid" in resp.text


def test_bootstrap_rejects_unsigned_admin_payload(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", _forge_unsigned_bearer())
    resp = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"].startswith("/login/")


def test_non_loopback_http_requires_session_secret() -> None:
    with pytest.raises(ConfigurationError, match="FORGE_SESSION_SECRET"):
        validate_http_runtime_security("0.0.0.0", ForgeConfig())


def test_non_loopback_http_refuses_bootstrap_bearer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", "bearer")
    with pytest.raises(ConfigurationError, match="CU_FORGE_BOOTSTRAP_BEARER"):
        validate_http_runtime_security("0.0.0.0", ForgeConfig(session_secret="session-secret"))


def test_bootstrap_refreshes_expired_session_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """A stale (expired) browser session must be refreshed from the env bearer.

    Reproduces the Forge→Brain "token expired" regression: after
    ``contextunity local auth login`` the env carries a fresh bearer, but the
    browser session still holds the previous, now-expired token. The bootstrap
    must re-seed the session instead of short-circuiting on SESSION_AUTH_KEY.
    """
    from starlette.requests import Request

    from contextunity.forge.auth.bootstrap import apply_env_bootstrap_session
    from contextunity.forge.auth.session_keys import SESSION_AUTH_KEY, SESSION_TOKEN_KEY
    from contextunity.forge.config import get_config

    expired_bearer, _, _ = mint_local_operator_token(
        project_id=FORGE_PROJECT, project_secret=TEST_SECRET, ttl_s=-10
    )
    fresh_bearer, _, _ = mint_local_operator_token(
        project_id=FORGE_PROJECT, project_secret=TEST_SECRET
    )
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", fresh_bearer)
    monkeypatch.setenv("CU_LOCAL_MODE", "1")
    monkeypatch.setenv("CU_PROJECT_SECRET", TEST_SECRET)
    monkeypatch.setenv("FORGE_HTTP_HOST", "127.0.0.1")
    reset_config()
    config = get_config()

    session: dict[str, object] = {SESSION_AUTH_KEY: True, SESSION_TOKEN_KEY: expired_bearer}
    request = Request({"type": "http", "method": "GET", "headers": [], "session": session})

    refreshed = apply_env_bootstrap_session(request, config)
    assert refreshed is True
    assert session[SESSION_TOKEN_KEY] == fresh_bearer


def test_bootstrap_keeps_valid_session_without_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    """A still-valid session must not be overwritten by the env bearer."""
    from starlette.requests import Request

    from contextunity.forge.auth.bootstrap import apply_env_bootstrap_session
    from contextunity.forge.auth.session_keys import SESSION_AUTH_KEY, SESSION_TOKEN_KEY
    from contextunity.forge.config import get_config

    valid_bearer, _, _ = mint_local_operator_token(
        project_id=FORGE_PROJECT, project_secret=TEST_SECRET
    )
    other_bearer, _, _ = mint_local_operator_token(
        project_id=FORGE_PROJECT, project_secret=TEST_SECRET
    )
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", other_bearer)
    monkeypatch.setenv("CU_LOCAL_MODE", "1")
    monkeypatch.setenv("CU_PROJECT_SECRET", TEST_SECRET)
    monkeypatch.setenv("FORGE_HTTP_HOST", "127.0.0.1")
    reset_config()
    config = get_config()

    session: dict[str, object] = {SESSION_AUTH_KEY: True, SESSION_TOKEN_KEY: valid_bearer}
    request = Request({"type": "http", "method": "GET", "headers": [], "session": session})

    refreshed = apply_env_bootstrap_session(request, config)
    assert refreshed is False
    assert session[SESSION_TOKEN_KEY] == valid_bearer
