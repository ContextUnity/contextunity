"""Public ContextForge dashboard route and authorization contracts."""

from __future__ import annotations

from collections.abc import Generator
from html import unescape
from pathlib import Path

import pytest
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.config import reset_core_config
from contextunity.core.config.models import SharedSecurityConfig
from contextunity.core.narrowing import as_str
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW
from contextunity.core.signing import reset_signing_backend
from contextunity.core.types import ContextUnitPayload, JsonDict
from starlette.testclient import TestClient
from support.forge_csrf import login_csrf_token
from support.trace_fixtures import canonical_terminal_trace, redigest_terminal_trace

from contextunity.forge.app import app
from contextunity.forge.auth.session_store import reset_forge_session_store
from contextunity.forge.config import ForgeConfig, reset_config, set_config
from contextunity.forge.dashboard.context_types import ChartDataPayload
from contextunity.forge.data.prompt_owner_client import PromptLookupResult

pytestmark = pytest.mark.usefixtures("offline_dashboard_clients")

_TEST_SECRET = "test-hmac-secret-for-forge-local"


def _bypass_dotenv(**_: object) -> None:
    return None


@pytest.fixture
def authenticated_client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    monkeypatch.setattr("contextunity.core.config.factory.load_dotenv_chain", _bypass_dotenv)
    bearer = _mint_bearer()
    reset_core_config()
    reset_config()
    reset_forge_session_store()
    set_config(
        ForgeConfig(local_mode=True, security=SharedSecurityConfig(platform_secret=_TEST_SECRET))
    )
    reset_signing_backend()
    try:
        client = TestClient(app, base_url="https://testserver")
        login = client.post(
            "/login/",
            data={"token": bearer, "csrf_token": login_csrf_token(client)},
            follow_redirects=False,
        )
        assert login.status_code == 302
        yield client
    finally:
        reset_core_config()
        reset_config()
        reset_forge_session_store()
        reset_signing_backend()


@pytest.fixture
def scoped_client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    monkeypatch.setattr("contextunity.core.config.factory.load_dotenv_chain", _bypass_dotenv)
    bearer = _mint_bearer(allowed_tenants=("acme",))
    reset_core_config()
    reset_config()
    reset_forge_session_store()
    set_config(
        ForgeConfig(local_mode=True, security=SharedSecurityConfig(platform_secret=_TEST_SECRET))
    )
    reset_signing_backend()
    try:
        client = TestClient(app, base_url="https://testserver")
        login = client.post(
            "/login/",
            data={"token": bearer, "csrf_token": login_csrf_token(client)},
            follow_redirects=False,
        )
        assert login.status_code == 302
        yield client
    finally:
        reset_core_config()
        reset_config()
        reset_forge_session_store()
        reset_signing_backend()


def _mint_bearer(*, allowed_tenants: tuple[str, ...] | None = None) -> str:
    bearer, _, _ = mint_local_operator_token(
        platform_secret=_TEST_SECRET,
        allowed_tenants=allowed_tenants,
    )
    return bearer


@pytest.fixture
def client() -> TestClient:
    """Starlette test client."""
    return TestClient(app)


def test_healthz_no_auth(client: TestClient) -> None:
    """Health-check endpoint should always be 200 (public path)."""
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_trace_detail(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    authenticated_client: TestClient,
) -> None:
    """The public trace route renders canonical SQLite trace detail data."""
    from support.sqlite_admin_client import SqliteAdminStorageClient

    storage = SqliteBrainStore(db_path=str(tmp_path / "trace-detail.sqlite3"), vector_dim=8)
    terminal = canonical_terminal_trace(
        tenant_id="dashboard",
        agent_id="router:dispatcher",
        graph_name="dashboard-trace",
        user_id="dashboard-user",
    )
    terminal["duration_ms"] = 42_000
    terminal["usage"] = {"input_tokens": 1_000, "output_tokens": 500, "cost_micros": 0}
    terminal["steps"] = [
        {
            "sequence": 0,
            "attempt_id": "11111111-1111-4111-8111-111111111111",
            "kind": "node",
            "name": "dispatcher-primary",
            "status": "succeeded",
            "duration_ms": 1,
            "usage": {"input_tokens": 1_000, "output_tokens": 500, "cost_micros": 0},
        }
    ]
    control = terminal["control_evidence"]
    assert isinstance(control, dict)
    control["node_attempts"] = 1
    redigest_terminal_trace(terminal)
    trace_id = (await storage.finalize_execution_trace(terminal_trace=terminal))["trace_id"]
    admin_client = SqliteAdminStorageClient(storage)
    monkeypatch.setattr(
        "contextunity.forge.data.brain_admin_client.BrainAdminClient",
        lambda: admin_client,
    )
    resp = authenticated_client.get(f"/traces/{trace_id}/")

    assert resp.status_code == 200
    assert f"trace_id:{trace_id}" in resp.text
    assert "Graph Journey" in resp.text
    assert "1 steps" in resp.text
    assert "dispatcher-primary" in resp.text
    assert 'href="https://testserver/traces/"' in resp.text
    assert "Related DebugCases" in resp.text
    assert f"tenant_id=dashboard&trace_id={trace_id}" in unescape(resp.text)


@pytest.mark.parametrize(
    ("path", "expected_page", "expected_offset", "previous_page", "next_page"),
    (
        ("/traces/", 1, 0, None, 2),
        ("/traces/?page=2", 2, 200, 1, 3),
        ("/traces/?page=3", 3, 400, 2, None),
    ),
)
async def test_trace_search_paginates_brain_total_with_scoped_navigation(
    monkeypatch: pytest.MonkeyPatch,
    scoped_client: TestClient,
    path: str,
    expected_page: int,
    expected_offset: int,
    previous_page: int | None,
    next_page: int | None,
) -> None:
    """The authenticated trace route forwards stable pages without tenant leakage."""
    calls: list[tuple[str | None, str | None, str | None, str | None, int, int]] = []

    class PaginatedTraceClient:
        async def admin_search_traces(
            self,
            *,
            tenant_id: str | None = None,
            graph_name: str | None = None,
            user_id: str | None = None,
            session_id: str | None = None,
            service: str | None = None,
            agent_id: str | None = None,
            status: str | None = None,
            hours: int | None = None,
            limit: int = 100,
            offset: int = 0,
        ) -> ContextUnitPayload:
            _ = service, agent_id, status, hours
            calls.append((tenant_id, graph_name, user_id, session_id, limit, offset))
            return {
                "traces": [
                    {
                        "id": f"trace-{offset}-a",
                        "tenant_id": "acme",
                        "trace_schema_version": "contextunity.execution-trace/v1",
                        "agent_id": "router:dispatcher",
                        "graph_name": "pagination",
                        "token_usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
                    },
                    {
                        "id": f"trace-{offset}-b",
                        "tenant_id": "acme",
                        "trace_schema_version": "contextunity.execution-trace/v1",
                        "agent_id": "worker:dispatcher",
                        "graph_name": "pagination",
                        "token_usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
                    },
                ],
                "total": 401,
            }

        async def get_filter_options(self, *, tenant_id: str | None = None) -> JsonDict:
            assert tenant_id == "acme"
            return {}

        async def close(self) -> None:
            return None

    monkeypatch.setattr(
        "contextunity.forge.data.brain_admin_client.BrainAdminClient",
        PaginatedTraceClient,
    )

    filters = "graph_name=%20pagination%20&user_id=operator-1&session_id=session-1"
    response = scoped_client.get(f"{path}{'&' if '?' in path else '?'}{filters}")

    assert response.status_code == 200
    assert calls == [("acme", " pagination ", "operator-1", "session-1", 200, expected_offset)]
    assert "401 results" in response.text
    assert f"Page {expected_page}" in response.text
    assert f"trace-{expected_offset}-a" in response.text
    assert f"trace-{expected_offset}-b" in response.text
    assert "tenant_id=acme" in response.text
    # The label catalog of the page has a "Next" of its own.
    navigation = response.text.partition('aria-label="Trace pagination"')[2].partition("</nav>")[0]
    assert f"Page {expected_page}" in navigation
    if previous_page is None:
        assert "Previous" not in navigation
    else:
        assert f"page={previous_page}" in navigation
    if next_page is None:
        assert "Next" not in navigation
    else:
        assert f"page={next_page}" in navigation


async def test_trace_search_asgi_renders_tenant_scoped_canonical_sqlite_row(
    monkeypatch: pytest.MonkeyPatch,
    scoped_client: TestClient,
    tmp_path: Path,
) -> None:
    """The public list renders only the canonical Brain row matching all filters."""
    from support.sqlite_admin_client import SqliteAdminStorageClient

    storage = SqliteBrainStore(db_path=str(tmp_path / "trace-list.sqlite3"), vector_dim=8)
    matched = canonical_terminal_trace(
        tenant_id="acme",
        agent_id="router:dispatcher",
        graph_name="rag",
        user_id="operator-1",
        session_id="session-1",
    )
    matched["usage"] = {"input_tokens": 11, "output_tokens": 7, "cost_micros": 0}
    matched["steps"] = [
        {
            "sequence": 0,
            "attempt_id": "11111111-1111-4111-8111-111111111111",
            "kind": "node",
            "name": "rag",
            "status": "succeeded",
            "duration_ms": 0,
            "usage": {"input_tokens": 11, "output_tokens": 7, "cost_micros": 0},
        }
    ]
    redigest_terminal_trace(matched)
    matched_trace_id = as_str(
        (await storage.finalize_execution_trace(terminal_trace=matched))["trace_id"]
    )
    assert matched_trace_id
    other_tenant = canonical_terminal_trace(
        tenant_id="other",
        agent_id="router:dispatcher",
        graph_name="rag",
        user_id="operator-1",
        session_id="session-1",
    )
    other_tenant_trace_id = as_str(
        (await storage.finalize_execution_trace(terminal_trace=other_tenant))["trace_id"]
    )
    assert other_tenant_trace_id
    other_filter = canonical_terminal_trace(
        tenant_id="acme",
        agent_id="worker:dispatcher",
        graph_name="other",
        user_id="operator-2",
        session_id="session-2",
    )
    other_filter_trace_id = as_str(
        (await storage.finalize_execution_trace(terminal_trace=other_filter))["trace_id"]
    )
    assert other_filter_trace_id
    admin_client = SqliteAdminStorageClient(storage)
    monkeypatch.setattr(
        "contextunity.forge.data.brain_admin_client.BrainAdminClient",
        lambda: admin_client,
    )

    response = scoped_client.get(
        "/traces/?graph_name=rag&user_id=operator-1&session_id=session-1&range=all"
    )

    assert response.status_code == 200
    assert "1 results" in response.text
    assert matched_trace_id in response.text
    assert other_tenant_trace_id not in response.text
    assert other_filter_trace_id not in response.text
    assert "Dispatcher" in response.text
    assert "rag" in response.text
    assert "18" in response.text


@pytest.mark.parametrize("page", ("", "zero", "0", "-1"))
def test_trace_search_rejects_malformed_page(
    authenticated_client: TestClient,
    page: str,
) -> None:
    response = authenticated_client.get(f"/traces/?page={page}")

    assert response.status_code == 400


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("graph_name", " "),
        ("user_id", "\t"),
        ("session_id", "\n"),
    ),
    ids=("graph-name-space", "user-id-tab", "session-id-newline"),
)
def test_trace_search_rejects_pairwise_whitespace_only_identity_filters_at_route_boundary(
    authenticated_client: TestClient,
    field: str,
    value: str,
) -> None:
    """The public route rejects whitespace-only identity filters before its builder runs."""
    response = authenticated_client.get("/traces/", params={field: value})

    assert response.status_code == 400
    assert response.text == f"{field} must not be whitespace-only"


async def test_execution_trace_detail_html_redacts_untrusted_prompt_content(
    monkeypatch: pytest.MonkeyPatch,
    authenticated_client: TestClient,
) -> None:
    """The authenticated HTML route never exposes execution-trace prompt source text."""
    secret = "untrusted dashboard prompt disclosure"
    trace: JsonDict = {
        "id": "trace-v6",
        "tenant_id": "dashboard",
        "project_id": "project-1",
        "trace_schema_version": "contextunity.execution-trace/v1",
        "agent_id": "router:planner",
        "graph_name": "project:project-1:planner",
        "timing_ms": 40,
        "token_usage": {
            "input_tokens": 12,
            "output_tokens": 5,
            "total_tokens": 17,
            "cost_micros": 321,
        },
        "steps": [
            {
                "sequence": 0,
                "attempt_id": "10000000-0000-4000-8000-000000000001",
                "kind": "model",
                "name": "planner",
                "status": "succeeded",
                "duration_ms": 20,
                "usage": {"input_tokens": 12, "output_tokens": 5, "cost_micros": 321},
            }
        ],
        "prompt_evidence": [{"role": "user", "redacted_preview": secret}],
        "metadata": {"user_query": secret, "steps": [{"tool_args": {"prompt": secret}}]},
        "security_flags": {},
    }

    class ExecutionTraceClient:
        async def admin_get_trace_details(
            self, trace_id: str, *, tenant_id: str | None = None
        ) -> JsonDict:
            assert trace_id == "trace-v6"
            assert tenant_id == "dashboard"
            return trace

        async def query_conversation_history(self, **_: object) -> list[JsonDict]:
            return []

        async def get_cells(self, **_: object) -> list[JsonDict]:
            return []

        async def close(self) -> None:
            return None

    monkeypatch.setattr(
        "contextunity.forge.data.brain_admin_client.BrainAdminClient",
        ExecutionTraceClient,
    )

    response = authenticated_client.get("/traces/trace-v6/?tenant_id=dashboard")

    assert response.status_code == 200
    assert USER_PROMPT_REDACTED_PREVIEW in response.text
    assert secret not in response.text


@pytest.mark.parametrize(
    ("scenario", "trace_identity", "owner_available", "expected_status"),
    (
        (
            "authorized",
            ("dashboard", "project-1", "prompts/planner.yaml", "sha256:abc"),
            True,
            "resolved",
        ),
        (
            "tenant-mismatch",
            ("other-tenant", "project-1", "prompts/planner.yaml", "sha256:abc"),
            True,
            "unauthorized",
        ),
        (
            "project-mismatch",
            ("dashboard", "other-project", "prompts/planner.yaml", "sha256:abc"),
            True,
            "unauthorized",
        ),
        (
            "prompt-reference-mismatch",
            ("dashboard", "project-1", "prompts/other.yaml", "sha256:abc"),
            True,
            "version_mismatch",
        ),
        (
            "prompt-version-mismatch",
            ("dashboard", "project-1", "prompts/planner.yaml", "sha256:other"),
            True,
            "version_mismatch",
        ),
        (
            "owner-unavailable",
            ("dashboard", "project-1", "prompts/planner.yaml", "sha256:abc"),
            False,
            "unavailable",
        ),
    ),
)
async def test_trace_detail_asgi_shows_only_router_authorized_system_prompt(
    monkeypatch: pytest.MonkeyPatch,
    authenticated_client: TestClient,
    scenario: str,
    trace_identity: tuple[str, str, str, str],
    owner_available: bool,
    expected_status: str,
) -> None:
    """The public ASGI trace page exposes system source only after exact Router ownership."""
    expected_identity = ("dashboard", "project-1", "prompts/planner.yaml", "sha256:abc")
    allowed_content = "authorized Router system prompt"
    owner_only_content = "router owner raw system prompt"
    preview = "bounded registered system prompt preview"
    raw_metadata = "raw metadata prompt must not render"
    raw_tool = "raw tool argument must not render"
    tenant_id, project_id, prompt_ref, prompt_version = trace_identity
    trace: JsonDict = {
        "id": f"trace-router-owner-{scenario}",
        "tenant_id": tenant_id,
        "project_id": project_id,
        "trace_schema_version": "contextunity.execution-trace/v1",
        "agent_id": "router:planner",
        "graph_name": "project:project-1:planner",
        "timing_ms": 40,
        "token_usage": {"input_tokens": 12, "output_tokens": 5, "cost_micros": 321},
        "steps": [],
        "prompt_evidence": [
            {
                "role": "system",
                "prompt_ref": prompt_ref,
                "prompt_version": prompt_version,
                "redacted_preview": preview,
            }
        ],
        "metadata": {
            "user_query": raw_metadata,
            "steps": [{"tool_args": {"prompt": raw_tool}}],
        },
        "security_flags": {},
    }

    class TraceClient:
        async def admin_get_trace_details(
            self, trace_id: str, *, tenant_id: str | None = None
        ) -> JsonDict:
            assert trace_id == trace["id"]
            assert tenant_id in {"dashboard", "other-tenant"}
            return trace

        async def query_conversation_history(self, **_: object) -> list[JsonDict]:
            return []

        async def get_cells(self, **_: object) -> list[JsonDict]:
            return []

        async def close(self) -> None:
            return None

    class RouterPromptOwnerBoundary:
        calls: list[tuple[str, str, str, str]] = []

        async def lookup_system_prompt(
            self,
            *,
            tenant_id: str,
            project_id: str,
            prompt_ref: str,
            prompt_version: str,
        ) -> PromptLookupResult:
            self.calls.append((tenant_id, project_id, prompt_ref, prompt_version))
            if not owner_available:
                raise RuntimeError("Router prompt owner unavailable")
            if (tenant_id, project_id) != expected_identity[:2]:
                return PromptLookupResult(
                    "unauthorized", prompt_ref, prompt_version, owner_only_content
                )
            if (prompt_ref, prompt_version) != expected_identity[2:]:
                return PromptLookupResult(
                    "resolved",
                    expected_identity[2],
                    expected_identity[3],
                    owner_only_content,
                )
            return PromptLookupResult("resolved", prompt_ref, prompt_version, allowed_content)

        async def close(self) -> None:
            return None

    owner = RouterPromptOwnerBoundary()
    monkeypatch.setattr(
        "contextunity.forge.data.brain_admin_client.BrainAdminClient",
        TraceClient,
    )
    monkeypatch.setattr(
        "contextunity.forge.data.prompt_owner_client.RouterPromptOwnerClient",
        lambda: owner,
    )

    response = authenticated_client.get(f"/traces/{trace['id']}/?tenant_id={tenant_id}")

    assert response.status_code == 200
    assert owner.calls == [trace_identity]
    assert expected_status in response.text
    assert raw_metadata not in response.text
    assert raw_tool not in response.text
    assert owner_only_content not in response.text
    if scenario == "authorized":
        assert allowed_content in response.text
    else:
        assert preview in response.text
        assert allowed_content not in response.text


@pytest.mark.parametrize(
    ("path", "detail"),
    (
        ("/debug-cases/?tenant_id=acme&state=closed", "state must be open or resolved"),
        (
            "/debug-cases/?tenant_id=acme&minimum_fault_count=zero",
            "minimum_fault_count must be an integer",
        ),
        (
            "/debug-cases/?tenant_id=acme&minimum_fault_count=0",
            "minimum_fault_count must be between 1 and 1000000",
        ),
        (
            "/debug-cases/?tenant_id=acme&minimum_fault_count=1000001",
            "minimum_fault_count must be between 1 and 1000000",
        ),
        ("/debug-cases/?tenant_id=acme&limit=zero", "limit must be an integer"),
        ("/debug-cases/?tenant_id=acme&limit=0", "limit must be between 1 and 100"),
        ("/debug-cases/?tenant_id=acme&limit=101", "limit must be between 1 and 100"),
        ("/debug-cases/?tenant_id=acme&recurring=", "recurring must be true or false"),
        ("/debug-cases/?tenant_id=acme&recurring=%20", "recurring must be true or false"),
        ("/debug-cases/?tenant_id=acme&recurring=sometimes", "recurring must be true or false"),
        ("/debug-cases/?tenant_id=acme&trace_id=", "trace_id must be a UUID"),
        ("/debug-cases/?tenant_id=acme&trace_id=%20", "trace_id must be a UUID"),
        ("/debug-cases/?tenant_id=acme&trace_id=not-a-uuid", "trace_id must be a UUID"),
        ("/debug-cases/?tenant_id=acme&graph_run_id=", "graph_run_id must be a UUID"),
        ("/debug-cases/?tenant_id=acme&graph_run_id=%20", "graph_run_id must be a UUID"),
        ("/debug-cases/?tenant_id=acme&graph_run_id=not-a-uuid", "graph_run_id must be a UUID"),
        (
            "/debug-cases/case-1/?tenant_id=acme&history_limit=zero",
            "history_limit must be an integer",
        ),
        (
            "/debug-cases/case-1/?tenant_id=acme&history_limit=0",
            "history_limit must be between 1 and 100",
        ),
        (
            "/debug-cases/case-1/?tenant_id=acme&history_limit=101",
            "history_limit must be between 1 and 100",
        ),
    ),
)
def test_debug_case_query_boundaries_fail_closed(
    authenticated_client: TestClient,
    path: str,
    detail: str,
) -> None:
    response = authenticated_client.get(path)

    assert response.status_code == 400
    assert response.text == detail


def test_trace_detail_without_trailing_slash_no_redirect(client: TestClient) -> None:
    """GET /traces/{id} must not 307 to add a slash (table links used to omit it)."""
    resp = client.get(
        "/traces/trace-uuid-here",
        follow_redirects=False,
        headers={"Accept": "application/json"},
    )
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"
    assert resp.json() == {"error": "Authentication required", "code": "UNAUTHENTICATED"}


def test_chart_data_api_requires_authentication(client: TestClient) -> None:
    resp = client.get("/api/chart-data/")

    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"
    assert resp.json() == {"error": "Authentication required", "code": "UNAUTHENTICATED"}


def test_dashboard_tenant_scope_defaults_to_single_allowed_tenant(
    monkeypatch: pytest.MonkeyPatch,
    scoped_client: TestClient,
) -> None:
    forwarded_tenants: list[str] = []

    async def chart_data_payload(*, tenant_id: str = "") -> ChartDataPayload:
        forwarded_tenants.append(tenant_id)
        return {"labels": ["now"], "completed": [1], "failed": [0], "running": [0]}

    monkeypatch.setattr(
        "contextunity.forge.dashboard.routes.chart_data_payload",
        chart_data_payload,
    )

    response = scoped_client.get("/api/chart-data/")

    assert response.status_code == 200
    assert response.json() == {"labels": ["now"], "completed": [1], "failed": [0], "running": [0]}
    assert forwarded_tenants == ["acme"]


def test_dashboard_tenant_scope_rejects_other_tenant(scoped_client: TestClient) -> None:
    response = scoped_client.get("/api/chart-data/?tenant_id=other")

    assert response.status_code == 403
    assert response.text == "tenant access denied"


def test_hierarchy_rendered_form_preserves_tenant_for_detail_get(
    monkeypatch: pytest.MonkeyPatch,
    scoped_client: TestClient,
) -> None:
    class DetailClient:
        calls: list[tuple[str, str | None]] = []

        async def admin_get_trace_details(
            self, trace_id: str, *, tenant_id: str | None = None
        ) -> JsonDict:
            self.calls.append((trace_id, tenant_id))
            return {"agent_id": "router:parent", "provenance": ["router:parent"]}

        async def close(self) -> None:
            return None

    monkeypatch.setattr(
        "contextunity.forge.data.brain_admin_client.BrainAdminClient",
        DetailClient,
    )

    rendered_form = scoped_client.get("/agents/hierarchy/")

    assert rendered_form.status_code == 200
    assert 'type="hidden" name="tenant_id" value="acme"' in rendered_form.text

    response = scoped_client.get("/agents/hierarchy/?trace_id=trace-1&tenant_id=acme")

    assert response.status_code == 200
    assert DetailClient.calls == [("trace-1", "acme")]


def test_hierarchy_rejects_unauthorized_tenant_before_trace_read(
    monkeypatch: pytest.MonkeyPatch,
    scoped_client: TestClient,
) -> None:
    class DetailClient:
        async def admin_get_trace_details(
            self, trace_id: str, *, tenant_id: str | None = None
        ) -> JsonDict:
            raise AssertionError("tenant authorization must happen before the detail read")

        async def close(self) -> None:
            return None

    monkeypatch.setattr(
        "contextunity.forge.data.brain_admin_client.BrainAdminClient",
        DetailClient,
    )

    response = scoped_client.get("/agents/hierarchy/?trace_id=trace-1&tenant_id=other")

    assert response.status_code == 403
    assert response.text == "tenant access denied"
