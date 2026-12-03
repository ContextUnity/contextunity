"""Forge HTTP auth — operator bearer bootstrap and login."""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Generator
from urllib.parse import parse_qs, urlsplit

import pytest
from contextunity.core.config import SharedSecurityConfig, reset_core_config
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.signing import reset_signing_backend
from httpx2 import Response
from starlette.testclient import TestClient
from support.forge_csrf import login_csrf_token

from contextunity.forge.app import app
from contextunity.forge.config import (
    ForgeConfig,
    reset_config,
    set_config,
    validate_http_runtime_security,
)
from contextunity.forge.dashboard.jinja_env import TEMPLATES_DIR

FORGE_PROJECT = "contextforge"
TEST_SECRET = "test-hmac-secret-for-forge-local"


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, base_url="https://testserver")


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


def _post_login(client: TestClient, token: str, *, next_path: str | None = None) -> Response:
    data = {"token": token, "csrf_token": login_csrf_token(client)}
    if next_path is not None:
        data["next"] = next_path
    return client.post("/login/", data=data, follow_redirects=False)


def _forge_unsigned_bearer() -> str:
    payload = {
        "token_id": "forged",
        "permissions": ["admin:all"],
        "allowed_tenants": ["tenant_a"],
    }
    raw = json.dumps(payload, sort_keys=True).encode()
    encoded = base64.b64encode(raw).decode()
    return f"kid.{encoded}.signature"


def test_ambient_bearer_does_not_open_browser_session(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    bearer = _mint_bearer()
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", bearer)
    api = client.get("/api/chart-data/", headers={"Accept": "application/json"})
    assert api.status_code == 401
    assert api.json()["code"] == "UNAUTHENTICATED"
    assert "set-cookie" not in api.headers

    home = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert home.status_code == 302
    assert home.headers["location"].startswith("/login/")
    assert "set-cookie" not in home.headers

    page = client.get("/login/", follow_redirects=False)
    assert page.status_code == 200
    after_page = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert after_page.status_code == 302


def test_cli_activated_local_shield_accepts_explicit_platform_bearer(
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

    resp = client.get("/", headers={"Authorization": f"Bearer {bearer}"})
    assert resp.status_code == 200
    assert "set-cookie" not in resp.headers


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
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", _mint_bearer())
    login = _post_login(client, bearer, next_path="/")
    assert login.status_code == 302
    assert login.headers["location"] == "/"
    assert client.cookies.get("session") is not None
    home = client.get("/", headers={"Accept": "text/html"})
    assert home.status_code == 200
    assert 'id="forge-grid-page"' in home.text


def test_browser_session_cookie_does_not_contain_operator_bearer(client: TestClient) -> None:
    bearer = _mint_bearer()

    response = _post_login(client, bearer, next_path="/")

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
    resp = _post_login(client, "not-a-token", next_path="/")
    assert resp.status_code == 401
    assert "Invalid" in resp.text


def test_paste_token_rejects_unsigned_admin_payload(client: TestClient) -> None:
    resp = _post_login(client, _forge_unsigned_bearer(), next_path="/")
    assert resp.status_code == 401
    assert "Invalid" in resp.text


def test_paste_token_rejects_expired_bearer(client: TestClient) -> None:
    expired, _, _ = mint_local_operator_token(platform_secret=TEST_SECRET, ttl_s=-10)
    resp = _post_login(client, expired, next_path="/")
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


def test_ambient_unsigned_admin_payload_does_not_authenticate(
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


def test_ambient_bearer_does_not_refresh_revoked_browser_session(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    from contextunity.forge.auth.session_store import get_forge_session_store

    login = _post_login(client, _mint_bearer())
    assert login.status_code == 302
    assert client.cookies.get("session") is not None
    store = get_forge_session_store()
    store.clear()
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", _mint_bearer())
    api = client.get("/api/chart-data/", headers={"Accept": "application/json"})
    assert api.status_code == 401

    renewed = _post_login(client, _mint_bearer())
    assert renewed.status_code == 302
    store.clear()
    page = client.get("/login/", follow_redirects=False)
    assert page.status_code == 200


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("/%5Cevil.example", "/"),
        ("/%255Cevil.example", "/"),
        ("/%2F%2Fevil.example", "/"),
        ("/%2Fevil.example", "/"),
        ("/%25252525255Cevil.example", "/"),
        ("/\tevil.example", "/"),
        ("/a\nb", "/"),
        ("/a\x00b", "/"),
        ("//evil.example", "/"),
        ("https://evil.example/", "/"),
        ("//[", "/"),
        ("https://[", "/"),
        ("javascript:alert(1)", "/"),
        ("/traces/?a=1&b=2", "/traces/?a=1&b=2"),
    ],
)
def test_login_redirect_accepts_only_same_origin_paths(
    client: TestClient, target: str, expected: str
) -> None:
    login = _post_login(client, _mint_bearer(), next_path=target)
    assert login.status_code == 302
    assert login.headers["location"] == expected

    page = client.get("/login/", params={"next": target}, follow_redirects=False)
    assert page.status_code == 302
    assert page.headers["location"] == expected


def test_auth_redirect_encodes_next_as_one_component(client: TestClient) -> None:
    resp = client.get("/traces/?a=1&b=2", headers={"Accept": "text/html"}, follow_redirects=False)
    assert resp.status_code == 302
    location = urlsplit(resp.headers["location"])
    assert location.path == "/login/"
    assert parse_qs(location.query) == {"next": ["/traces/?a=1&b=2"]}


_FORM = {"Content-Type": "application/x-www-form-urlencoded"}
_MULTIPART = {"Content-Type": "multipart/form-data; boundary=zz"}


@pytest.mark.parametrize("path", ["/login/", "/logout/", "/grid/preferences/"])
@pytest.mark.parametrize(
    ("headers", "body"),
    [
        (_FORM, b"token=x"),
        (_FORM, b"csrf_token=wrong-token"),
        ({"X-CSRFToken": "wrong-token"}, b""),
        ({"Content-Type": "multipart/form-data"}, b"x"),
        (_MULTIPART, b"--zz\r\nbroken"),
        (_MULTIPART, b"--zz\r\nContent-Disposition: form-data\r\n\r\nv\r\n--zz--\r\n"),
        (_FORM, b"csrf_token=TOKEN&pad=" + b"a" * (1 << 20)),
    ],
)
def test_unsafe_requests_without_valid_parseable_csrf_token_are_rejected(
    client: TestClient, path: str, headers: dict[str, str], body: bytes
) -> None:
    bearer = _mint_bearer()
    assert _post_login(client, bearer).status_code == 302
    content = body.replace(b"TOKEN", client.cookies["csrftoken"].encode())
    headers = {"Accept": "application/json", "Authorization": f"Bearer {bearer}", **headers}

    resp = client.post(path, content=content, headers=headers, follow_redirects=False)

    assert resp.status_code == 403
    assert resp.json()["code"] == "CSRF_FAILED"


def test_cross_site_post_without_session_is_rejected(client: TestClient) -> None:
    resp = client.post("/login/", data={"token": _mint_bearer()}, follow_redirects=False)
    assert resp.status_code == 403
    assert client.cookies.get("session") is None


def test_logout_is_post_only_and_rotated_token_is_required(client: TestClient) -> None:
    before_login = login_csrf_token(client)
    assert client.get("/logout/", follow_redirects=False).status_code == 405

    bearer = _mint_bearer()
    login = client.post(
        "/login/",
        data={"token": bearer},
        headers={"X-CSRFToken": before_login},
        follow_redirects=False,
    )
    assert login.status_code == 302
    rotated = client.cookies.get("csrftoken")
    assert rotated and rotated != before_login

    stale = client.post("/logout/", headers={"X-CSRFToken": before_login}, follow_redirects=False)
    assert stale.status_code == 403
    logout = client.post(
        "/logout/", data={"csrf_token": rotated}, files={"f": b""}, follow_redirects=False
    )
    assert logout.status_code == 302
    assert logout.headers["location"] == "/login/"
    assert client.cookies.get("csrftoken") is None
    home = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert home.status_code == 302


_SCRIPT_SRC = re.compile(r"script-src ([^;]+)")
_INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)(?![^>]*application/json)([^>]*)>")


def _assert_nonce_csp(resp: Response) -> None:
    assert resp.headers["x-content-type-options"] == "nosniff"
    match = _SCRIPT_SRC.search(resp.headers["content-security-policy"])
    assert match is not None
    script_src = match.group(1)
    assert "unsafe-inline" not in script_src
    assert "unsafe-eval" not in script_src
    nonce = re.search(r"'nonce-([^']+)'", script_src)
    assert nonce is not None
    inline_attrs = _INLINE_SCRIPT.findall(resp.text)
    assert inline_attrs
    assert all(f'nonce="{nonce.group(1)}"' in attrs for attrs in inline_attrs)


def test_html_responses_carry_nonce_csp(client: TestClient) -> None:
    page = client.get("/login/")
    _assert_nonce_csp(page)
    assert _post_login(client, _mint_bearer()).status_code == 302
    home = client.get("/", headers={"Accept": "text/html"})
    assert home.status_code == 200
    _assert_nonce_csp(home)
    api = client.get("/api/chart-data/", headers={"Accept": "application/json"})
    assert "content-security-policy" not in api.headers


def test_forge_templates_have_no_inline_handlers_or_unnonced_scripts() -> None:
    handler = re.compile(r"<[^>]*\son[a-z]+\s*=", re.IGNORECASE)
    for template in TEMPLATES_DIR.rglob("*.html"):
        source = template.read_text()
        assert handler.search(source) is None, template
        for attrs in _INLINE_SCRIPT.findall(source):
            assert 'nonce="{{ csp_nonce() }}"' in attrs, template
