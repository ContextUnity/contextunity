# ContextView — Agent Instructions

Observability Dashboard: Django admin UI, gRPC AdminService, MCP diagnostic tools, trace inspection, memory browsing, and system analytics.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)

## Entry & Execution

Run from monorepo root (`contextunity/`) unless noted.

| Task | Command |
|------|---------|
| Workspace | `services/view/` |
| Run | `uv run python manage.py runserver 0.0.0.0:8300` (or `mise run view`) |
| Migrate | `uv run python manage.py migrate` |
| Tests | `uv run --package contextunity-view pytest services/view/tests` |
| Lint | `cd services/view && uv run ruff check .` |
| Types | `uv run basedpyright --project pyrightconfig.json --warnings` (repo root) |
| Core guards (if touching SDK/gRPC clients) | [type-boundaries.md §8.1](../../docs/architecture/type-boundaries.md) |

## Type hardening & skills

New View code at gRPC/SDK seams should use core types (`ContextUnitPayload`, `JsonDict`) per L0–L4. Do not add `cast` / `Any` for boundary fixes.

| Trigger | Skill |
|---------|-------|
| Typing, admin/gRPC payloads, Pydantic models | **`contract-boundaries`** (primary) → **`type-validation`** |
| Bug / regression | `diagnose` |
| Implementation loop | `tdd` |

Workflow: [/contract-boundaries](../../.agents/workflows/contract-boundaries.md). Monorepo: [AGENTS.md](../../AGENTS.md).

## Platform Invariants
Follow `packages/core/AGENTS.md` for proto, config, exception, and token rules. In this service:
- **Config**: use `SharedConfig` / View Django settings — no bare `os.getenv()` or `os.environ` in logic.
- **Exceptions**: inherit `contextunity.core.exceptions.ContextUnityError`.
- **Crypto/tokens**: use `contextunity.core.token_utils` — no inline HMAC or encryption.

## Strict Boundaries & Dashboard Invariants
1. **Django Templates Only**: All dashboard frontends MUST use standard Django server-side template rendering with partial component includes. Heavy client-side JavaScript frameworks (React, Vue, etc.) are strictly FORBIDDEN.
2. **Telemetry and Trace Isolation**: View retrieves trace telemetry, agent episodes, and memory facts exclusively by querying ContextBrain via `BrainDataClient` (gRPC). It must not query Brain's database directly.
3. **Admin Verification & Auth**: All observability RPCs and routes require `admin:read` or `admin:write` token scopes. Mutations (e.g. updating agent permissions, triggering self-healing) require double-check verification (`_require_admin()` helper).
4. **Agent Configurations**: Agent configurations are persisted in View's local Django database. Real-time run runtimes are resolved dynamically.
