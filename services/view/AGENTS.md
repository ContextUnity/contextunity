# ContextView — Agent Instructions

Observability Dashboard: Django admin UI, gRPC AdminService, MCP diagnostic tools, trace inspection, memory browsing, and system analytics.

## Entry & Execution
- **Workspace**: `services/view/`
- **Run**: `uv run python manage.py runserver 0.0.0.0:8300` (or `mise run view`)
- **Migrate**: `uv run python manage.py migrate`
- **Tests**: `uv run --package contextunity-view pytest`
- **Lint**: `uv run ruff check .`

## Strict Boundaries & Dashboard Invariants
1. **Django Templates Only**: All dashboard frontends MUST use standard Django server-side template rendering with partial component includes. Heavy client-side JavaScript frameworks (React, Vue, etc.) are strictly FORBIDDEN.
2. **Telemetry and Trace Isolation**: View retrieves trace telemetry, agent episodes, and memory facts exclusively by querying ContextBrain via `BrainDataClient` (gRPC). It must not query Brain's database directly.
3. **Admin Verification & Auth**: All observability RPCs and routes require `admin:read` or `admin:write` token scopes. Mutations (e.g. updating agent permissions, triggering self-healing) require double-check verification (`_require_admin()` helper).
4. **Agent Configurations**: Agent configurations are persisted in View's local Django database. Real-time run runtimes are resolved dynamically.
