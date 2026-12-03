"""HTTP smoke: explicit bearer login readies the authenticated dashboard shell."""

from __future__ import annotations

import pytest
from contextunity.core.config import SharedSecurityConfig, reset_core_config
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.signing import reset_signing_backend
from starlette.testclient import TestClient
from support.forge_csrf import login_csrf_token

from contextunity.forge.app import app
from contextunity.forge.config import ForgeConfig, reset_config, set_config


def ignore_dotenv_chain() -> None:
    """Keep this HTTP smoke test independent from local dotenv files."""


def test_dashboard_explicit_login_readies_authenticated_shell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "contextunity.core.config.factory.load_dotenv_chain",
        ignore_dotenv_chain,
    )
    platform_secret = "test-platform-secret-for-dashboard-bootstrap-auth"

    # reset_config()/reset_core_config()/reset_signing_backend() mutate
    # process-global singletons that monkeypatch cannot undo — without a
    # matching reset on exit, this test's contextforge-scoped signing state
    # leaks into whatever test runs next in the same process (the same bug
    # class fixed in tests/integration_inproc/conftest.py's inproc_auth_env).
    reset_config()
    reset_core_config()
    reset_signing_backend()
    set_config(
        ForgeConfig(
            local_mode=True,
            security=SharedSecurityConfig(platform_secret=platform_secret),
        )
    )
    reset_signing_backend()
    try:
        bearer, _, _ = mint_local_operator_token(platform_secret=platform_secret)
        http = TestClient(app, base_url="https://testserver")
        login = http.post(
            "/login/",
            data={"token": bearer, "csrf_token": login_csrf_token(http)},
            follow_redirects=False,
        )
        assert login.status_code == 302
        resp = http.get("/", headers={"Accept": "text/html"}, follow_redirects=False)

        assert resp.status_code == 200
        assert "Authentication required" not in resp.text
        assert '<nav class="cu-nav" id="main-nav">' in resp.text
        assert 'id="forge-grid-page"' in resp.text
    finally:
        reset_config()
        reset_core_config()
        reset_signing_backend()
