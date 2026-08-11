"""ContextForge dashboard HTTP routes — basic smoke tests.

Tests that routes exist and return either 200 (rendered) or 401/403 (auth blocked).
Does NOT test data logic — that's WS-5.
"""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken
from contextunity.core.permissions import Permissions
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.testclient import TestClient

from contextunity.forge.app import app
from contextunity.forge.dashboard.routes import (
    _dashboard_tenant_id,
    _strict_query_bool,
    _strict_query_uuid,
    routes,
)

pytestmark = pytest.mark.usefixtures("offline_dashboard_clients")


@pytest.fixture
def client() -> TestClient:
    """Starlette test client."""
    return TestClient(app)


def test_healthz_no_auth(client: TestClient) -> None:
    """Health-check endpoint should always be 200 (public path)."""
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_dashboard_index(client: TestClient) -> None:
    """GET / — should return 200 (rendered) or 401/403 (auth blocked)."""
    resp = client.get("/")
    assert resp.status_code in (200, 401, 403)


def test_agents_list(client: TestClient) -> None:
    """GET /agents/ — should return 200 or 401/403."""
    resp = client.get("/agents/")
    assert resp.status_code in (200, 401, 403)


def test_agent_detail(client: TestClient) -> None:
    """GET /agents/{agent_id}/ — should return 200 or 401/403."""
    resp = client.get("/agents/42/")
    assert resp.status_code in (200, 401, 403)


def test_agent_hierarchy(client: TestClient) -> None:
    """GET /agents/hierarchy/ — should return 200 or 401/403."""
    resp = client.get("/agents/hierarchy/")
    assert resp.status_code in (200, 401, 403)


def test_agent_hierarchy_by_trace(client: TestClient) -> None:
    """GET /agents/hierarchy/{trace_id}/ — should return 200 or 401/403."""
    resp = client.get("/agents/hierarchy/trace-123/")
    assert resp.status_code in (200, 401, 403)


def test_legacy_generic_event_routes_are_absent() -> None:
    paths = {route.path for route in routes}
    assert "/events/" not in paths
    assert "/events/{event_id}/" not in paths


def test_memory_stats(client: TestClient) -> None:
    """GET /memory/ — should return 200 or 401/403."""
    resp = client.get("/memory/")
    assert resp.status_code in (200, 401, 403)


def test_legacy_memory_event_route_is_absent() -> None:
    assert "/memory/events/" not in {route.path for route in routes}


def test_traces_search(client: TestClient) -> None:
    """GET /traces/ — should return 200 or 401/403."""
    resp = client.get("/traces/")
    assert resp.status_code in (200, 401, 403)


def test_trace_detail(client: TestClient) -> None:
    """GET /traces/{trace_id}/ — should return 200 or 401/403."""
    resp = client.get("/traces/trace-uuid-here/")
    assert resp.status_code in (200, 401, 403)


def test_debug_case_query_types_fail_closed() -> None:
    from starlette.exceptions import HTTPException

    assert _strict_query_bool("true", name="recurring") is True
    assert _strict_query_bool("0", name="recurring") is False
    assert _strict_query_uuid("550e8400-e29b-41d4-a716-446655440000", name="trace_id") == (
        "550e8400-e29b-41d4-a716-446655440000"
    )
    for raw in ("", "   ", "sometimes"):
        with pytest.raises(HTTPException) as malformed_bool:
            _strict_query_bool(raw, name="recurring")
        assert malformed_bool.value.status_code == 400
    for raw in ("", "   ", "not-a-uuid"):
        with pytest.raises(HTTPException) as malformed_uuid:
            _strict_query_uuid(raw, name="trace_id")
        assert malformed_uuid.value.status_code == 400
    assert _strict_query_bool(None, name="recurring") is False
    assert _strict_query_uuid(None, name="trace_id") is None


def test_debug_case_routes_are_distinct_from_traces_and_generic_events() -> None:
    paths = {route.path for route in routes}
    assert "/debug-cases/" in paths
    assert "/debug-cases/{case_id}/" in paths
    assert "/events/" not in paths


def test_trace_detail_without_trailing_slash_no_redirect(client: TestClient) -> None:
    """GET /traces/{id} must not 307 to add a slash (table links used to omit it)."""
    resp = client.get(
        "/traces/trace-uuid-here",
        follow_redirects=False,
        headers={"Accept": "application/json"},
    )
    assert resp.status_code != 307
    assert resp.status_code in (200, 401, 403)


def test_chart_data_api(client: TestClient) -> None:
    """GET /api/chart-data/ — should return JSON 200 or 401/403."""
    resp = client.get("/api/chart-data/")
    assert resp.status_code in (200, 401, 403)
    if resp.status_code == 200:
        data = resp.json()
        assert isinstance(data, dict)


def _tenant_request(query_string: bytes = b"") -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "query_string": query_string,
            "headers": [],
        }
    )


def test_dashboard_tenant_scope_defaults_to_single_allowed_tenant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = ContextToken(
        token_id="scoped",
        permissions=(Permissions.ADMIN_READ,),
        allowed_tenants=("acme",),
    )
    monkeypatch.setattr(
        "contextunity.forge.dashboard.routes.get_token_from_request", lambda _: token
    )

    assert _dashboard_tenant_id(_tenant_request()) == "acme"


def test_dashboard_tenant_scope_rejects_other_tenant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = ContextToken(
        token_id="scoped",
        permissions=(Permissions.ADMIN_READ,),
        allowed_tenants=("acme",),
    )
    monkeypatch.setattr(
        "contextunity.forge.dashboard.routes.get_token_from_request", lambda _: token
    )

    with pytest.raises(HTTPException) as exc_info:
        _dashboard_tenant_id(_tenant_request(b"tenant_id=other"))
    assert exc_info.value.status_code == 403
