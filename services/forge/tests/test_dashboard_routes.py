"""ContextForge dashboard HTTP routes — basic smoke tests.

Tests that routes exist and return either 200 (rendered) or 401/403 (auth blocked).
Does NOT test data logic — that's WS-5.
"""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from contextunity.forge.app import app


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
    """GET /agents/{pk:int}/ — should return 200 or 401/403."""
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


def test_events_search(client: TestClient) -> None:
    """GET /events/ — should return 200 or 401/403."""
    resp = client.get("/events/")
    assert resp.status_code in (200, 401, 403)


def test_event_detail(client: TestClient) -> None:
    """GET /events/{event_id}/ — should return 200 or 401/403."""
    resp = client.get("/events/event-uuid-here/")
    assert resp.status_code in (200, 401, 403)


def test_memory_stats(client: TestClient) -> None:
    """GET /memory/ — should return 200 or 401/403."""
    resp = client.get("/memory/")
    assert resp.status_code in (200, 401, 403)


def test_memory_events(client: TestClient) -> None:
    """GET /memory/events/ — should return 200 or 401/403."""
    resp = client.get("/memory/events/")
    assert resp.status_code in (200, 401, 403)


def test_traces_search(client: TestClient) -> None:
    """GET /traces/ — should return 200 or 401/403."""
    resp = client.get("/traces/")
    assert resp.status_code in (200, 401, 403)


def test_trace_detail(client: TestClient) -> None:
    """GET /traces/{trace_id}/ — should return 200 or 401/403."""
    resp = client.get("/traces/trace-uuid-here/")
    assert resp.status_code in (200, 401, 403)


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
