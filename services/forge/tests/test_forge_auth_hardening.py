"""Forge single async verifier, exact bearer binding, write gating, and script integrity."""

from __future__ import annotations

import base64
import time
from collections import OrderedDict
from collections.abc import Callable, Generator
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path
from typing import override
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import pytest
from contextunity.core.config import SharedSecurityConfig, reset_core_config
from contextunity.core.config.models import RedisConfig
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.permissions import Permissions
from contextunity.core.security.backend_resolver import cache_session_verifier
from contextunity.core.signing import HmacBackend, reset_signing_backend
from contextunity.core.token_utils import serialize_token
from contextunity.core.token_utils.identity import TokenKind
from contextunity.core.tokens import ContextToken, PlatformBound, ProjectBound, TokenBuilder
from contextunity.core.types import is_json_dict
from fakeredis import FakeServer, FakeStrictRedis
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route
from starlette.testclient import TestClient
from starlette.types import Receive, Scope, Send
from support.forge_csrf import login_csrf_token

from contextunity.forge.app import create_app
from contextunity.forge.auth.middleware import ForgeAuthMiddleware
from contextunity.forge.auth.operator_bearer import resolve_operator_bearer_string
from contextunity.forge.auth.session_keys import SESSION_AUTH_KEY, SESSION_ID_KEY
from contextunity.forge.auth.session_store import get_forge_session_store, reset_forge_session_store
from contextunity.forge.auth.web_security import PINNED_SCRIPTS, pin_script_integrity
from contextunity.forge.config import ForgeConfig, reset_config, set_config
from contextunity.forge.dashboard.jinja_env import TEMPLATES_DIR

_SECRET = "test-platform-secret-for-forge-auth-hardening"
_SHIELD_URL = "shield.local:50054"
_REDIS_URL = "redis://localhost:6379/0"
_PROJECT = "acme"
_EPOCH_KEY = f"contextunity:epoch:{_PROJECT}"
_ISSUED_AT = time.time()


def _config(*, local: bool = True, shield: bool = False, redis: str = _REDIS_URL) -> ForgeConfig:
    return ForgeConfig(
        local_mode=local,
        shield_url=_SHIELD_URL if shield else "",
        redis=RedisConfig(enabled=bool(redis), url=redis or _REDIS_URL),
        security=SharedSecurityConfig(platform_secret=_SECRET),
    )


@pytest.fixture(autouse=True)
def forge_auth(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[None, None, None]:
    """Configure Forge with a bootstrap bearer that must never leak into a request."""
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", _platform_bearer(user_id="bootstrap"))
    reset_core_config()
    reset_config()
    reset_forge_session_store()
    set_config(_config().model_copy(update={"data_dir": str(tmp_path)}))
    yield
    reset_core_config()
    reset_config()
    reset_forge_session_store()
    reset_signing_backend()


@pytest.fixture
def session_signer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Ed25519Backend:
    """Return a Shield project signer whose public key is in a cache scoped to this test."""
    cache: OrderedDict[tuple[str, str], object] = OrderedDict()
    monkeypatch.setattr("contextunity.core.security.backend_resolver._session_verifiers", cache)
    private, public = str(tmp_path / "signing.key"), str(tmp_path / "signing.pub")
    Ed25519Backend.generate_keypair(private, public)
    kid = f"{_PROJECT}:session-001"
    cache_session_verifier(
        shield_url=_SHIELD_URL,
        kid=kid,
        backend=Ed25519Backend(public_key_path=public, kid=kid),
    )
    return Ed25519Backend(private_key_path=private, kid=kid)


def _token(permission: str = Permissions.ADMIN_READ, *, user_id: str = "operator") -> ContextToken:
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(permission,),
        ttl_s=86400,
        project_binding=PlatformBound(),
        user_id=user_id,
    )
    return replace(token, revocation_id=f"rev-{user_id}")


def _platform_bearer(permission: str = Permissions.ADMIN_READ, *, user_id: str = "operator") -> str:
    return serialize_token(
        _token(permission, user_id=user_id), backend=HmacBackend("platform", _SECRET)
    )


async def _echo_bearer(_request: Request) -> Response:
    """Return the bearer that downstream Brain, Shield, and Router clients would send."""
    return PlainTextResponse(resolve_operator_bearer_string())


async def _plant_session_token(request: Request) -> Response:
    """Serve a public path that stores a valid token where Core's sync helper would read it."""
    if "fail" in request.query_params:
        raise RuntimeError("boom")
    request.session["context_token"] = _platform_bearer()
    return await _echo_bearer(request)


def _client() -> TestClient:
    app = create_app()
    methods = ["GET", "POST", "PUT", "PATCH", "DELETE"]
    app.router.routes.insert(0, Route("/probe/", _echo_bearer, methods=methods))
    app.router.routes.insert(0, Route("/static/probe", _plant_session_token))

    async def checked(scope: Scope, receive: Receive, send: Send) -> None:
        """Check, in the context of the request, that the app restores the bearer it replaced."""
        before = resolve_operator_bearer_string()
        try:
            await app(scope, receive, send)
        finally:
            assert resolve_operator_bearer_string() == before

    return TestClient(
        checked, base_url="https://testserver", headers={"Accept": "application/json"}
    )


def _login(client: TestClient, bearer: str) -> int:
    data = {"token": bearer, "csrf_token": login_csrf_token(client)}
    return client.post("/login/", data=data, follow_redirects=False).status_code


def _browser_keys(client: TestClient) -> set[str]:
    """Return the login keys that the signed session cookie holds."""
    claims = base64.b64decode(client.cookies["session"].split(".")[0])
    return {key for key in (SESSION_AUTH_KEY, SESSION_ID_KEY) if key.encode() in claims}


@pytest.mark.parametrize(
    ("header", "prefix"), [("Authorization", "Bearer "), ("X-Context-Token", "")]
)
def test_request_binds_exactly_the_header_token_and_never_the_bootstrap(
    forge_revocation_redis: FakeServer, header: str, prefix: str
) -> None:
    caller, live = _platform_bearer(user_id="caller"), _platform_bearer(user_id="live")
    weak = _platform_bearer(Permissions.TRACE_READ, user_id="weak")
    client = _client()
    headers = {header: f"{prefix}{caller}"}

    response = client.get("/probe/", headers=headers)
    assert (response.status_code, response.text) == (200, caller)
    assert "set-cookie" not in response.headers
    assert client.get("/login/", headers=headers, follow_redirects=False).status_code == 200
    assert _login(client, weak) == 401
    assert client.get("/probe/").status_code == 401

    assert _login(client, live) == 302
    response = client.get("/probe/", headers=headers)
    assert (response.status_code, response.text) == (200, caller)
    denied = client.get("/probe/", headers={header: f"{prefix}{weak}"})
    assert denied.status_code == 403
    assert denied.json()["error"] == "Insufficient permissions — admin:read required"
    assert client.get("/probe/").text == live
    csrf = {"X-CSRFToken": client.cookies["csrftoken"]}
    assert client.post("/probe/", headers=csrf).status_code == 403

    # A header or public request never consults the browser session, so it cannot close it.
    revocations = FakeStrictRedis(server=forge_revocation_redis)
    _ = revocations.set("contextunity:revoked:rev-live", "1")
    for path, value, expected in (
        ("/probe/", f"{prefix}{caller}", (200, caller)),
        ("/probe/", f"{prefix}{weak}", (403, None)),
        ("/probe/", f"{prefix}{live}", (401, None)),
        ("/probe/", "   ", (401, None)),
        ("/static/probe", f"{prefix}{caller}", (200, "")),
    ):
        response = client.get(path, headers={header: value})
        text = response.text if response.status_code == 200 else None
        assert (response.status_code, text) == expected
        assert _browser_keys(client) == {SESSION_AUTH_KEY, SESSION_ID_KEY}
    _ = revocations.delete("contextunity:revoked:rev-live")
    assert client.get("/probe/").text == live

    with pytest.raises(RuntimeError, match="boom"):
        _ = client.get("/static/probe?fail=1", headers=headers)
    assert resolve_operator_bearer_string() not in ("", caller, live)  # bootstrap, outside requests


@pytest.mark.parametrize(
    "headers",
    [
        [("Authorization", "Bearer TOKEN"), ("X-Context-Token", "TOKEN")],
        [("Authorization", "Bearer forged"), ("X-Context-Token", "TOKEN")],
        [("Authorization", "Bearer TOKEN"), ("X-Context-Token", "forged")],
        [("Authorization", "Bearer TOKEN"), ("Authorization", "Bearer TOKEN")],
        [("X-Context-Token", "TOKEN"), ("X-Context-Token", "TOKEN")],
        [("Authorization", "Basic TOKEN")],
        [("Authorization", "Bearer ")],
        [("X-Context-Token", "   ")],
        [("X-Context-Token", "Bearer TOKEN")],
        [("X-Context-Token", "forged")],
        [("Authorization", "Bearer REVOKED")],
        [("X-Context-Token", "REVOKED")],
    ],
)
def test_rejected_header_credentials_get_401_even_with_a_live_session(
    forge_revocation_redis: FakeServer, headers: list[tuple[str, str]]
) -> None:
    _ = FakeStrictRedis(server=forge_revocation_redis).set("contextunity:revoked:rev-revoked", "1")
    caller, live = _platform_bearer(user_id="caller"), _platform_bearer(user_id="live")
    revoked = _platform_bearer(user_id="revoked")
    presented = [(n, v.replace("TOKEN", caller).replace("REVOKED", revoked)) for n, v in headers]
    client = _client()
    assert client.get("/static/probe").status_code == 200
    assert client.get("/probe/").status_code == 401  # the planted token is no credential

    for logged_in in (False, True):
        if logged_in:
            assert _login(client, live) == 302
        for accept in ("application/json", "text/html"):
            response = client.get(
                "/probe/", headers=[("Accept", accept), *presented], follow_redirects=False
            )
            assert response.status_code == 401
            assert response.json()["code"] == "UNAUTHENTICATED"
            assert response.headers["www-authenticate"] == "Bearer"
    assert client.get("/probe/").text == live


_PLATFORM = _token()
_SESSION = replace(
    _PLATFORM,
    token_kind=TokenKind.SESSION,
    project_binding=ProjectBound(_PROJECT),
    iat=_ISSUED_AT,
)
_PRODUCTION_SHIELD = _config(local=False, shield=True)
_REVOKED_KEY = "contextunity:revoked:rev-operator"
_REVOKED = {_REVOKED_KEY: "1"}


@pytest.mark.parametrize(
    ("config", "token", "store", "accepted"),
    [
        (_config(), _PLATFORM, {}, True),
        (_config(), _PLATFORM, _REVOKED, False),
        (_config(), _PLATFORM, None, False),
        (_config(local=False), _PLATFORM, {}, True),
        (_config(local=False, redis=""), _PLATFORM, {}, False),
        (_config(redis="redis://revocation.test:6379/0"), _PLATFORM, {}, False),
        (_config(redis=f"{_REDIS_URL}?db=1"), _PLATFORM, {}, False),
        (_config(shield=True), _PLATFORM, {}, True),
        (_PRODUCTION_SHIELD, _PLATFORM, {}, False),
        (_config(), replace(_PLATFORM, project_binding=None), {}, False),
        (_config(), replace(_PLATFORM, project_binding=ProjectBound("other")), {}, False),
        (_config(), replace(_PLATFORM, exp_unix=None), {}, False),
        (_config(), replace(_PLATFORM, exp_unix=float("nan")), {}, False),
        (_config(), replace(_PLATFORM, exp_unix=float("inf")), {}, False),
        (_PRODUCTION_SHIELD, _SESSION, {}, True),
        (_PRODUCTION_SHIELD, _SESSION, {_EPOCH_KEY: str(_ISSUED_AT + 1)}, False),
        (_PRODUCTION_SHIELD, replace(_SESSION, project_binding=ProjectBound("other")), {}, False),
        (_config(), _SESSION, {}, False),
    ],
)
def test_headers_and_login_share_one_verdict(
    forge_revocation_redis: FakeServer,
    session_signer: Ed25519Backend,
    config: ForgeConfig,
    token: ContextToken,
    store: dict[str, str] | None,
    accepted: bool,
) -> None:
    """``store`` holds the revocation keys; ``None`` is an unreachable Redis."""
    for key, value in (store or {}).items():
        _ = FakeStrictRedis(server=forge_revocation_redis).set(key, value)
    forge_revocation_redis.connected = store is not None
    client = _client()
    set_config(config)
    is_session = token.token_kind is TokenKind.SESSION
    signer = session_signer if is_session else HmacBackend("platform", _SECRET)
    bearer = serialize_token(token, backend=signer)

    assert _login(client, bearer) == (302 if accepted else 401)
    client.cookies.clear()
    for headers in ({"Authorization": f"Bearer {bearer}"}, {"X-Context-Token": bearer}):
        assert client.get("/probe/", headers=headers).status_code == (200 if accepted else 401)


@pytest.mark.parametrize(
    ("path", "accept", "status"),
    [
        ("/probe/", "application/json", 401),
        ("/probe/", "text/html", 302),
        ("/api/chart-data/", "text/html", 401),
        ("/login/", "text/html", 200),
    ],
)
def test_revocation_closes_an_open_browser_session(
    forge_revocation_redis: FakeServer, path: str, accept: str, status: int
) -> None:
    client = _client()
    bearer = _platform_bearer()
    assert _login(client, bearer) == 302
    assert client.get("/probe/").text == bearer
    stolen_cookie = client.cookies["session"]

    revocations = FakeStrictRedis(server=forge_revocation_redis)
    _ = revocations.set(_REVOKED_KEY, "1")
    response = client.get(path, headers={"Accept": accept}, follow_redirects=False)
    assert response.status_code == status
    if status == 302:
        assert response.headers["location"] == "/login/?next=%2Fprobe%2F"
    assert _browser_keys(client) == set()

    _ = revocations.delete(_REVOKED_KEY)  # the session itself is gone, not only refused once
    assert client.get("/probe/").status_code == 401
    client.cookies.clear()
    replay = client.get("/probe/", headers={"Cookie": f"session={stolen_cookie}"})
    assert replay.status_code == 401
    assert _browser_keys(client) == set()


def _during_revocation_check(monkeypatch: pytest.MonkeyPatch, event: Callable[[], None]) -> None:
    async def exists(_self: object, *_keys: str) -> int:
        event()
        return 0

    monkeypatch.setattr("fakeredis.aioredis.FakeRedis.exists", exists)


def test_session_closed_during_verification_is_not_used(monkeypatch: pytest.MonkeyPatch) -> None:
    for path, status in (("/probe/", 401), ("/login/", 200)):
        client = _client()
        assert _login(client, _platform_bearer()) == 302
        with monkeypatch.context() as patch:
            _during_revocation_check(patch, get_forge_session_store().clear)
            assert client.get(path, follow_redirects=False).status_code == status
        assert _browser_keys(client) == set()


def test_token_expiring_during_verification_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    client, bearer = _client(), _platform_bearer()
    after_expiry = time.time() + 90_000
    with monkeypatch.context() as patch:  # the verifier accepts, then the login reads its clock
        patch.setattr("contextunity.forge.auth.login.time", lambda: after_expiry)
        assert _login(client, bearer) == 401

    def expire() -> None:
        monkeypatch.setattr("contextunity.core.tokens.time.time", lambda: after_expiry)

    _during_revocation_check(monkeypatch, expire)
    response = client.get("/probe/", headers={"X-Context-Token": bearer})
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("method", "path", "permission", "missing"),
    [
        ("POST", "/probe/", Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
        ("PUT", "/probe/", Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
        ("PATCH", "/probe/", Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
        ("DELETE", "/probe/", Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
        ("POST", "/probe/", Permissions.ADMIN_WRITE, None),
        ("GET", "/probe/", Permissions.ADMIN_READ, None),
        ("POST", "/grid/preferences/", Permissions.ADMIN_READ, None),
        ("POST", "/grid/preferences/", Permissions.TRACE_READ, Permissions.ADMIN_READ),
    ],
)
def test_unsafe_methods_need_admin_write_except_own_preferences(
    method: str, path: str, permission: str, missing: str | None
) -> None:
    client = _client()
    headers = {
        "X-CSRFToken": login_csrf_token(client),
        "Authorization": f"Bearer {_platform_bearer(permission)}",
    }

    response = client.request(method, path, json={"grid_id": "g", "searches": []}, headers=headers)

    assert response.status_code == (403 if missing else 200)
    if missing:
        assert response.json()["error"] == f"Insufficient permissions — {missing} required"


def test_explicit_write_path_overrides_the_preference_exception() -> None:
    path = "/grid/preferences/"
    app = Starlette(
        routes=[Route(path, _echo_bearer)],
        middleware=[
            Middleware(SessionMiddleware, secret_key="test"),
            Middleware(ForgeAuthMiddleware, write_paths=frozenset({path})),
        ],
    )

    response = TestClient(app).get(path, headers={"X-Context-Token": _platform_bearer()})

    assert response.status_code == 403


class _ScriptCensus(HTMLParser):
    """Require a catalog pin on every external script of ``html``; keep its runtime config."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.urls: set[str] = set()
        self.config: str = ""
        self._element: str | None = None
        self.feed(html)

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        self._element = values.get("id")
        url = values.get("src") or ""
        if tag == "script" and urlsplit(url).netloc:
            assert values.get("integrity") == PINNED_SCRIPTS.get(url, "a catalog digest")
            assert values.get("crossorigin") == "anonymous"
            self.urls.add(url)

    @override
    def handle_data(self, data: str) -> None:
        if self._element == "grid-view-config":
            self.config += data.strip()


_HTMX, _ECHARTS = PINNED_SCRIPTS
_PIN = f"integrity='{PINNED_SCRIPTS[_ECHARTS]}' crossorigin=anonymous"
_PINNED_TAG = f"<SCRIPT {_PIN} SRC='{_ECHARTS}'></SCRIPT>"
_UNPINNED_TAGS = (
    f"<script src='{_ECHARTS}'></script>",
    f"<script src={_ECHARTS}></script>",
    f"<SCRIPT SRC='{_ECHARTS}'></SCRIPT>",
    f"<script {_PIN} src='{_ECHARTS.removeprefix('https:')}'></script>",
    f"<script {_PIN} src='{_HTMX}'></script>",
    f"<script {_PIN} src='//cdn.test/a.js'></script>",
    _PINNED_TAG.replace("integrity", "data-integrity"),
    _PINNED_TAG.replace("crossorigin", "data-crossorigin"),
)
_BUNDLES = ("chartsCdn", "agGridCdn", "chartsPlugin", "agGridPlugin", "filterWorkspacePlugin")


@pytest.mark.parametrize("tag", _UNPINNED_TAGS)
def test_script_census_rejects_every_unpinned_spelling(tag: str) -> None:
    assert _ScriptCensus(_PINNED_TAG).urls == {_ECHARTS}
    with pytest.raises(AssertionError):
        _ = _ScriptCensus(tag)


@pytest.mark.parametrize(
    ("tag", "kept"),
    [
        ("", ""),
        *((tag, "") for tag in _UNPINNED_TAGS),
        (_PINNED_TAG.replace("SCRIPT", "img"), ""),
        (_PINNED_TAG, _ECHARTS),
        (f'<script src="{_ECHARTS}"></script>', _ECHARTS),  # the package writes this tag
    ],
)
def test_runtime_config_keeps_only_pinned_external_scripts(tag: str, kept: str) -> None:
    def page(url: str) -> str:
        other = {"i18n": "<é&>", "css": "//cdn.test/a.css"}
        config = json_dumps(dict.fromkeys(_BUNDLES, url) | other, ensure_ascii=False)
        for char in "<>&":
            config = config.replace(char, f"\\u{ord(char):04x}")
        return f"<p id='grid-view-config'>a</p><script id='grid-view-config'>{config}</script>{tag}"

    for url, left in ((_ECHARTS, kept), ("//cdn.test/a.js", ""), ("/a.js", "/a.js")):
        assert pin_script_integrity(page(url)).startswith(page(left).removesuffix(tag))
    for config in ("", "[]", '{"chartsCdn":1}'):
        html = f"<script id='grid-view-config'>{config}</script>"
        assert pin_script_integrity(html) == html


@pytest.mark.usefixtures("offline_dashboard_clients")
def test_external_scripts_are_pinned_in_templates_and_rendered_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    templates = [_ScriptCensus(path.read_text()).urls for path in TEMPLATES_DIR.rglob("*.html")]
    assert set().union(*templates) == set(PINNED_SCRIPTS)

    client = _client()
    client.headers["X-Context-Token"] = _platform_bearer(Permissions.ADMIN_ALL)

    def census(path: str) -> _ScriptCensus:
        page = client.get(path)
        assert page.status_code == 200
        script_src = page.headers["content-security-policy"].partition("script-src ")[2]
        found = _ScriptCensus(page.text)
        assert found.urls <= set(script_src.partition(";")[0].split())
        return found

    login = census("/login/")
    assert (login.urls, login.config) == ({_HTMX}, "")
    for path, traces, charts in (
        ("/", '[{"hour": "10:00", "count": 1}]', _ECHARTS),  # the package writes this ECharts tag
        ("/agents/hierarchy/", "[]", _ECHARTS),
        ("/", "[]", ""),
        ("/agents/", "[]", ""),
    ):
        index = AsyncMock(return_value={"total_agents": 0, "traces_per_hour_json": traces})
        monkeypatch.setattr("contextunity.forge.dashboard.routes.index_context", index)
        found = census(path)
        assert found.urls == {_HTMX, charts} - {""}
        config = json_loads(found.config)
        assert is_json_dict(config)
        bundles = [str(config[key]) for key in _BUNDLES]
        assert bundles[0] == charts
        assert all(url.startswith("/grid/static/") for url in bundles[1:])
