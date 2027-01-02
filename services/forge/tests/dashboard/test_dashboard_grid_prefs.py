"""Grid preferences POST + SqlitePrefs (WS-4)."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from pathlib import Path

import pytest
from contextunity.core.config import SharedSecurityConfig, reset_core_config
from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend, reset_signing_backend
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import ContextToken, PlatformBound, TokenBuilder
from grid_view_spec.types.host import GridPrefs
from starlette.testclient import TestClient
from support.forge_csrf import login_csrf_token

from contextunity.forge.auth.operator_bearer import resolve_context_token_from_bearer
from contextunity.forge.auth.session_store import reset_forge_session_store
from contextunity.forge.config import ForgeConfig, reset_config, set_config
from contextunity.forge.dashboard.host import SqlitePrefs, close_default_sqlite_prefs

_TEST_SECRET = "test-platform-secret-for-dashboard-grid-preferences"


@pytest.fixture
def prefs_db(tmp_path: Path) -> SqlitePrefs:
    return SqlitePrefs(tmp_path / "grid_prefs.sqlite")


@pytest.fixture
def configured_forge_auth(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Generator[ForgeConfig, None, None]:
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    monkeypatch.setenv("CU_PLATFORM_SECRET", _TEST_SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    reset_core_config()
    reset_config()
    reset_forge_session_store()
    close_default_sqlite_prefs()
    config = ForgeConfig(
        host="127.0.0.1",
        local_mode=True,
        data_dir=str(tmp_path),
        security=SharedSecurityConfig(platform_secret=_TEST_SECRET),
    )
    set_config(config)
    reset_signing_backend()
    yield config
    close_default_sqlite_prefs()
    reset_core_config()
    reset_config()
    reset_forge_session_store()
    reset_signing_backend()


def test_sqlite_prefs_roundtrip(prefs_db: SqlitePrefs) -> None:
    prefs = GridPrefs(
        col_presets={"default": [{"colId": "a", "width": 300}], "page": {"order": ["a", "b"]}},
        searches=("q1",),
    )
    prefs_db.save("subject-1", "forge_traces", col_presets=prefs.col_presets)
    prefs_db.save("subject-1", "forge_traces", searches=prefs.searches)
    loaded = prefs_db.get("subject-1", "forge_traces")
    assert loaded.col_presets == prefs.col_presets
    assert loaded.searches == prefs.searches


def _signed_bearer(token: ContextToken) -> str:
    return serialize_token(token, backend=HmacBackend("platform", _TEST_SECRET))


def test_production_app_grid_preferences_require_admin_read_and_persist(
    configured_forge_auth: ForgeConfig,
) -> None:
    """Production Forge ASGI gates and persists GridView preferences."""
    from contextunity.forge.app import app as forge_app

    client = TestClient(forge_app, base_url="https://testserver", raise_server_exceptions=False)
    csrf_headers = {"Accept": "application/json", "X-CSRFToken": login_csrf_token(client)}
    payload = {
        "grid_id": "forge_traces",
        "colPresets": {"mine": {"visibility": {"a": True}}},
        "searches": ["hello"],
    }
    missing_csrf = client.post(
        "/grid/preferences/",
        json=payload,
        headers={"Accept": "application/json"},
    )
    assert missing_csrf.status_code == 403
    assert missing_csrf.json()["code"] == "CSRF_FAILED"

    unauthenticated = client.post(
        "/grid/preferences/",
        json=payload,
        headers=csrf_headers,
    )
    assert unauthenticated.status_code == 401

    invalid_bearer = client.post(
        "/grid/preferences/",
        json=payload,
        headers={**csrf_headers, "Authorization": "Bearer malformed"},
    )
    assert invalid_bearer.status_code == 401

    denied_token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.TRACE_READ,),
        ttl_s=60,
        project_binding=PlatformBound(),
        user_id="denied-user",
    )
    denied_bearer = _signed_bearer(denied_token)
    verified_denied = asyncio.run(
        resolve_context_token_from_bearer(denied_bearer, configured_forge_auth)
    )
    assert verified_denied is not None
    assert not verified_denied.has_permission(Permissions.ADMIN_READ)
    denied_client = TestClient(
        forge_app, base_url="https://testserver", raise_server_exceptions=False
    )
    non_authorized = denied_client.post(
        "/grid/preferences/",
        json=payload,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {denied_bearer}",
            "X-CSRFToken": login_csrf_token(denied_client),
        },
        follow_redirects=False,
    )
    assert non_authorized.status_code == 403
    assert non_authorized.json() == {
        "error": "Insufficient permissions — admin:read required",
        "code": "FORBIDDEN",
    }
    denied_store = SqlitePrefs(configured_forge_auth.state_db_path("grid_prefs.sqlite"))
    try:
        denied_prefs = denied_store.get("denied-user", "forge_traces")
        assert denied_prefs.col_presets == {}
        assert denied_prefs.searches == ()
    finally:
        denied_store.close()

    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.ADMIN_READ,),
        ttl_s=60,
        project_binding=PlatformBound(),
        user_id="user-42",
    )
    assert token.permissions == (Permissions.ADMIN_READ,)
    assert not token.has_permission(Permissions.ADMIN_ALL)
    authorized_client = TestClient(
        forge_app, base_url="https://testserver", raise_server_exceptions=False
    )
    authorized_headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {_signed_bearer(token)}",
        "X-CSRFToken": login_csrf_token(authorized_client),
    }

    preexisting_prefs = GridPrefs(
        col_presets={"before": {"visibility": {"old": True}}},
        searches=("before",),
    )
    preexisting_store = SqlitePrefs(configured_forge_auth.state_db_path("grid_prefs.sqlite"))
    try:
        preexisting_store.save(
            "user-42",
            "forge_traces",
            col_presets=preexisting_prefs.col_presets,
            searches=preexisting_prefs.searches,
        )
    finally:
        preexisting_store.close()

    for route in ("export/pdf", "export/xlsx", "lazy", "filter-dictionary"):
        refused = authorized_client.get(f"/grid/{route}/", headers=authorized_headers)
        assert refused.status_code == 403, route  # Forge registers no guard for data routes

    malformed_json = authorized_client.post(
        "/grid/preferences/",
        content=b"{",
        headers={**authorized_headers, "Content-Type": "application/json"},
    )
    assert malformed_json.status_code == 400
    assert malformed_json.json() == {"status": "error", "message": "Invalid JSON"}

    missing_grid_id = authorized_client.post(
        "/grid/preferences/",
        json={"colPresets": {}, "searches": []},
        headers=authorized_headers,
    )
    assert missing_grid_id.status_code == 400
    assert missing_grid_id.json() == {
        "status": "error",
        "message": "Missing grid_id parameter",
    }

    wrong_shape = authorized_client.post(
        "/grid/preferences/",
        json={"grid_id": "forge_traces", "colPresets": [], "searches": "text"},
        headers=authorized_headers,
    )
    assert wrong_shape.status_code == 200  # a part of a wrong shape keeps its stored value

    store_before_success = SqlitePrefs(configured_forge_auth.state_db_path("grid_prefs.sqlite"))
    try:
        unchanged_prefs = store_before_success.get("user-42", "forge_traces")
        assert unchanged_prefs.col_presets == preexisting_prefs.col_presets
        assert unchanged_prefs.searches == preexisting_prefs.searches
    finally:
        store_before_success.close()

    persisted = authorized_client.post(
        "/grid/preferences/",
        json=payload,
        headers=authorized_headers,
    )
    assert persisted.status_code == 200
    assert persisted.json() == {"status": "ok"}
    assert configured_forge_auth.state_db_path("grid_prefs.sqlite").is_file()
    close_default_sqlite_prefs()
    reopened_store = SqlitePrefs(configured_forge_auth.state_db_path("grid_prefs.sqlite"))
    try:
        stored = reopened_store.get("user-42", "forge_traces")
        assert stored.col_presets == {"mine": {"visibility": {"a": True}}}
        assert stored.searches == ("hello",)
    finally:
        reopened_store.close()
