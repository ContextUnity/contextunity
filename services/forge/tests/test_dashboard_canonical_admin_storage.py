"""HTTP smoke: dashboard renders when CU_FORGE_BOOTSTRAP_BEARER is set."""

from __future__ import annotations

import pytest
from contextunity.core.config import reset_core_config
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

    # reset_config()/reset_core_config()/reset_signing_backend() mutate
    # process-global singletons that monkeypatch cannot undo — without a
    # matching reset on exit, this test's contextforge-scoped signing state
    # leaks into whatever test runs next in the same process (the same bug
    # class fixed in tests/integration_inproc/conftest.py's inproc_auth_env,
    # see planner/roadmap/phase-01/tasks/brain-sdk-blackboard-parity.md).
    reset_config()
    reset_core_config()
    reset_signing_backend()
    try:
        http = TestClient(app)
        for path in ("/", "/traces/"):
            resp = http.get(path, headers={"Accept": "text/html"}, follow_redirects=False)
            assert resp.status_code != 401, path
            assert "Authentication required" not in resp.text
    finally:
        reset_config()
        reset_core_config()
        reset_signing_backend()
