"""Forge HTTP auth — operator bearer bootstrap and login."""

from __future__ import annotations

import base64
import json
from collections.abc import Generator

import pytest
from contextunity.core.config import SharedSecurityConfig, reset_core_config
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.signing import reset_signing_backend
from starlette.testclient import TestClient

from contextunity.forge.app import app
from contextunity.forge.config import (
    ForgeConfig,
    reset_config,
    set_config,
    validate_http_runtime_security,
)

FORGE_PROJECT = "contextforge"
TEST_SECRET = "test-hmac-secret-for-forge-local"


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def reset_forge_config(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    async def index_context(*, tenant_id: str) -> dict[str, object]:
        del tenant_id
        return {"total_agents": 0, "traces_per_hour_json": "[]"}

    monkeypatch.setattr(
        "contextunity.forge.dashboard.routes.index_context",
        index_context,
    )

    def skip_load_dotenv_chain(*, max_parents: int = 8) -> None:
        del max_parents

    monkeypatch.setattr(
        "contextunity.core.config.factory.load_dotenv_chain",
        skip_load_dotenv_chain,
    )
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    monkeypatch.setenv("CU_PLATFORM_SECRET", TEST_SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    from contextunity.forge.auth.session_store import reset_forge_session_store

    reset_core_config()
    reset_config()
    reset_forge_session_store()
    set_config(
        ForgeConfig(
            local_mode=True,
            security=SharedSecurityConfig(platform_secret=TEST_SECRET),
        )
    )
    reset_signing_backend()
    yield
    reset_core_config()
    reset_config()
    reset_forge_session_store()
    reset_signing_backend()


def _mint_bearer() -> str:
    bearer, _, _exp = mint_local_operator_token(
        platform_secret=TEST_SECRET,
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


def test_cli_activated_local_shield_accepts_platform_bearer_without_fallback(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    bearer = _mint_bearer()
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", bearer)
    set_config(
        ForgeConfig(
            local_mode=True,
            shield_url="shield.local:50054",
            security=SharedSecurityConfig(
                platform_secret=TEST_SECRET,
                project_secret="bootstrap-secret",
            ),
        )
    )

    resp = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)

    assert resp.status_code != 401
    assert "Authentication required" not in resp.text


def test_cu_local_mode_env_cannot_enable_forge_platform_hmac_with_shield(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    bearer = _mint_bearer()
    monkeypatch.setenv("CU_LOCAL_MODE", "1")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "shield.local:50054")
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", bearer)
    reset_config()

    resp = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)

    assert resp.status_code == 302
    assert resp.headers["location"].startswith("/login/")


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
    assert '<form method="post" action="/login/"' in resp.text
    assert '<textarea name="token"' in resp.text


def test_paste_token_login(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    bearer = _mint_bearer()
    login = client.post(
        "/login/",
        data={"token": bearer, "next": "/"},
        follow_redirects=False,
    )
    assert login.status_code == 302
    assert login.headers["location"] == "/"
    assert client.cookies.get("session") is not None
    home = client.get("/", headers={"Accept": "text/html"})
    assert home.status_code == 200


def mcp_case_bearer_never_authenticates_dashboard(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    monkeypatch.setenv("CU_FORGE_MCP_BEARER", _mint_bearer())

    response = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)

    assert response.status_code == 302
    assert response.headers["location"].startswith("/login/")


def test_browser_session_cookie_does_not_contain_operator_bearer(client: TestClient) -> None:
    bearer = _mint_bearer()

    response = client.post(
        "/login/",
        data={"token": bearer, "next": "/"},
        follow_redirects=False,
    )

    assert response.status_code == 302
    session_cookie = client.cookies.get("session")
    assert session_cookie is not None
    encoded_payload = session_cookie.split(".", 1)[0]
    decoded_payload = base64.b64decode(encoded_payload + "=" * (-len(encoded_payload) % 4)).decode()
    assert bearer not in decoded_payload


def test_server_side_session_expires(monkeypatch: pytest.MonkeyPatch) -> None:
    import contextunity.forge.auth.session_store as session_store_module
    from contextunity.forge.auth.session_store import ForgeSessionStore

    now = 100.0
    monkeypatch.setattr(session_store_module, "monotonic", lambda: now)
    store = ForgeSessionStore(ttl_seconds=10)
    session_id = store.create("bearer")
    assert store.get(session_id) == "bearer"

    now = 111.0
    assert store.get(session_id) is None


def test_paste_token_rejects_invalid(client: TestClient) -> None:
    resp = client.post("/login/", data={"token": "not-a-token", "next": "/"})
    assert resp.status_code == 401
    assert "Invalid" in resp.text


def test_paste_token_rejects_unsigned_admin_payload(client: TestClient) -> None:
    resp = client.post("/login/", data={"token": _forge_unsigned_bearer(), "next": "/"})
    assert resp.status_code == 401
    assert "Invalid" in resp.text


def test_paste_token_rejects_expired_bearer(client: TestClient) -> None:
    expired, _, _ = mint_local_operator_token(platform_secret=TEST_SECRET, ttl_s=-10)
    resp = client.post("/login/", data={"token": expired, "next": "/"})
    assert resp.status_code == 401
    assert "Invalid" in resp.text


def test_direct_authorization_rejects_expired_bearer(client: TestClient) -> None:
    expired, _, _ = mint_local_operator_token(platform_secret=TEST_SECRET, ttl_s=-10)
    resp = client.get(
        "/api/lab/context",
        headers={"Authorization": f"Bearer {expired}", "Accept": "application/json"},
        follow_redirects=False,
    )
    assert resp.status_code == 401


def test_session_store_deadline_is_bounded_by_token_ttl(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.auth import session_store

    moments = iter([100.0, 100.0, 102.0])
    monkeypatch.setattr(session_store, "monotonic", lambda: next(moments))
    store = session_store.ForgeSessionStore(ttl_seconds=3600)
    session_id = store.create("bearer", ttl_seconds=1.0)
    assert store.get(session_id) == "bearer"
    assert store.get(session_id) is None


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
    """A stale opaque browser session must be refreshed from the env bearer."""
    from starlette.requests import Request

    from contextunity.forge.auth.bootstrap import apply_env_bootstrap_session
    from contextunity.forge.auth.session_keys import SESSION_AUTH_KEY, SESSION_ID_KEY
    from contextunity.forge.auth.session_store import get_forge_session_store
    from contextunity.forge.config import get_config

    expired_bearer, _, _ = mint_local_operator_token(platform_secret=TEST_SECRET, ttl_s=-10)
    fresh_bearer, _, _ = mint_local_operator_token(platform_secret=TEST_SECRET)
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", fresh_bearer)
    monkeypatch.setenv("FORGE_HTTP_HOST", "127.0.0.1")
    config = get_config()

    store = get_forge_session_store()
    session: dict[str, object] = {
        SESSION_AUTH_KEY: True,
        SESSION_ID_KEY: store.create(expired_bearer),
    }
    request = Request({"type": "http", "method": "GET", "headers": [], "session": session})

    refreshed = apply_env_bootstrap_session(request, config)
    assert refreshed is True
    assert store.get(str(session[SESSION_ID_KEY])) == fresh_bearer


def test_bootstrap_keeps_valid_session_without_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    """A still-valid opaque session must not be overwritten by the env bearer."""
    from starlette.requests import Request

    from contextunity.forge.auth.bootstrap import apply_env_bootstrap_session
    from contextunity.forge.auth.session_keys import SESSION_AUTH_KEY, SESSION_ID_KEY
    from contextunity.forge.auth.session_store import get_forge_session_store
    from contextunity.forge.config import get_config

    valid_bearer, _, _ = mint_local_operator_token(platform_secret=TEST_SECRET)
    other_bearer, _, _ = mint_local_operator_token(platform_secret=TEST_SECRET)
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", other_bearer)
    monkeypatch.setenv("FORGE_HTTP_HOST", "127.0.0.1")
    config = get_config()

    store = get_forge_session_store()
    session: dict[str, object] = {
        SESSION_AUTH_KEY: True,
        SESSION_ID_KEY: store.create(valid_bearer),
    }
    request = Request({"type": "http", "method": "GET", "headers": [], "session": session})

    refreshed = apply_env_bootstrap_session(request, config)
    assert refreshed is False
    assert store.get(str(session[SESSION_ID_KEY])) == valid_bearer
