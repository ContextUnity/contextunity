"""Forge HTTP auth — login, CLI bootstrap, and HMAC identity."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from contextunity.forge.app import app
from contextunity.forge.auth.hmac_identity import (
    mint_dashboard_hmac_bearer_for_project,
    reset_dashboard_hmac_cache,
)
from contextunity.forge.config import reset_config

FORGE_PROJECT = "contextforge"
TEST_SECRET = "test-hmac-secret-for-forge-local"


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def _reset_forge_config() -> None:
    reset_config()
    reset_dashboard_hmac_cache()
    yield
    reset_config()
    reset_dashboard_hmac_cache()


def _bootstrap_env(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("CU_PROJECT_SECRET", TEST_SECRET)
    reset_config()
    bearer = mint_dashboard_hmac_bearer_for_project(FORGE_PROJECT, TEST_SECRET)
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", bearer)
    return bearer


def test_cli_bootstrap_establishes_session_without_login(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    _bootstrap_env(monkeypatch)
    resp = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert resp.status_code != 401
    assert "Authentication required" not in resp.text


def test_cu_local_mode_alone_does_not_bypass_auth(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    monkeypatch.setenv("CU_LOCAL_MODE", "1")
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    monkeypatch.delenv("CU_PROJECT_SECRET", raising=False)
    reset_config()
    resp = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"].startswith("/login/")


def test_unauthenticated_html_redirects_to_login(client: TestClient) -> None:
    resp = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"].startswith("/login/?next=")


def test_unauthenticated_api_returns_json_401(client: TestClient) -> None:
    resp = client.get("/api/chart-data/", headers={"Accept": "application/json"})
    assert resp.status_code == 401
    assert resp.json()["code"] == "UNAUTHENTICATED"


def test_login_page_is_public(client: TestClient) -> None:
    resp = client.get("/login/")
    assert resp.status_code == 200
    assert "Sign in" in resp.text


def test_password_login_uses_hmac_identity_for_session(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    monkeypatch.setenv("CU_PROJECT_SECRET", TEST_SECRET)
    monkeypatch.setenv("FORGE_DASHBOARD_PASSWORD", "dev-secret")
    reset_config()

    login = client.post(
        "/login/",
        data={"password": "dev-secret", "next": "/"},
        follow_redirects=True,
    )
    assert login.status_code != 401

    home = client.get("/", headers={"Accept": "text/html"})
    assert home.status_code != 401


def test_password_login_rejects_wrong_password(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    monkeypatch.setenv("FORGE_DASHBOARD_PASSWORD", "dev-secret")
    reset_config()
    resp = client.post("/login/", data={"password": "wrong", "next": "/"})
    assert resp.status_code == 401
    assert "Invalid password" in resp.text
