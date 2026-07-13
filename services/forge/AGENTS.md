# ContextForge — Agent Instructions

Consolidated observability (Forge Mode dashboards) and Lab tooling for ContextUnity.
Merges former `services/view` (ContextView) and `services/workshop` (ContextWorkshop) into one
Starlette-based service with a unified FastMCP process.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)
**Operator auth:** [docs/reference/operator-auth.md](../../docs/reference/operator-auth.md)
**Consolidation plan (complete):** [H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md](../../../planner/plans/complete/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md)
**Admin tooling plan (complete):** [H-forge-dashboard-admin-tooling-unification-brain-admin-mcp-cli-auth.md](../../../planner/plans/complete/forge/H-forge-dashboard-admin-tooling-unification-brain-admin-mcp-cli-auth.md)

## Ports

| Process | Port | Protocol |
|---------|------|----------|
| HTTP (Starlette / uvicorn) | **8300** | HTTP/1.1, ASGI |
| MCP server | **8301** | FastMCP streamable-http / SSE / stdio |

Brain observability reads use **Brain Admin gRPC** on Brain's port (`CU_BRAIN_GRPC_URL`, default 50051) via `BrainAdminClient` — Forge does not host a separate Admin gRPC servicer.

## Entry & Execution

Run from `services/forge/` (same as other CU services) unless noted.

| Task | Command |
|------|---------|
| Workspace | `services/forge/` |
| Run | `mise run forge` |
| Local via CLI | `contextunity local auth login` → `contextunity local up` (sets bearer + local HMAC verifier env) |
| Standalone | export bearer from credentials — see `services/forge/.env.example` |
| MCP | `mise run mcp` |
| Tests | `mise run test` or `uv run pytest tests/` |
| Lint | `mise run lint` |
| Types (forge scope) | from monorepo root: `uv run basedpyright services/forge/src/contextunity/forge --warnings` |
| Monorepo gate | from monorepo root: `uv run basedpyright --project pyrightconfig.json --warnings` |

## Process Architecture

ContextForge runs as **two separate processes** — never one:

1. **`python -m contextunity.forge`** — Starlette ASGI on port 8300.
2. **`python -m contextunity.forge mcp`** (or `contextunity-forge mcp`) — standalone FastMCP
   server on port 8301.

The MCP server is **never** spawned inside the ASGI worker lifecycle.

### stdio vs. HTTP MCP transport

| Transport | Auth | Notes |
|-----------|------|-------|
| **stdio** (Cursor, default local use) | Trusts OS user — no bearer required | Documented below |
| **streamable-http / SSE** | Requires `CU_FORGE_MCP_BEARER` **or** verified `ContextToken` with `admin:read` | Fails closed without auth config |

MCP HTTP binds `127.0.0.1` by default. Set `FORGE_MCP_INSECURE=1` only in controlled
environments; never expose `0.0.0.0` in production.

## Security Invariants

1. **`mint_service_token` is FORBIDDEN** in all of `services/forge/src/`.
   Forge does **not** mint operator tokens. CLI mints locally; Forge receives
   `CU_FORGE_BOOTSTRAP_BEARER` and forwards the same bearer to Brain gRPC.
   See [operator-auth.md](../../docs/reference/operator-auth.md) and `auth/operator_bearer.py`.

2. **`CU_PROJECT_SECRET` on Forge is local verifier-only** — allowed only for `CU_LOCAL_MODE=1` local HMAC bearer verification. Forge must never mint operator tokens from it.

3. **Brain reads via Brain Admin RPC** (`admin:read` token) — no direct SQL, no
   `brain_db` imports, no `SET LOCAL app.current_tenant = '*'`.

4. **Lab doc-index tenant is `_doc`** (Phase 0 Decision #1) — `ForgeConfig.brain_tenant` default is `_doc`.

5. **Subprocess tools** (`run_ruff`, `run_tests`) must never receive a Brain write token.
   HTTP MCP defaults to read-only tool surface; `action` tier requires `admin:write` token.

## Platform Invariants

Follow `packages/core/AGENTS.md` for proto, config, exception, and token rules. In this
service:

- **Config**: use `ForgeConfig` / `get_config()` — no bare `os.getenv()` or `os.environ`.
- **Exceptions**: inherit `contextunity.core.exceptions.ContextUnityError`.
- **Crypto/tokens**: use `contextunity.core.token_utils` — no inline HMAC or encryption.

## Layout Guide

```text
src/contextunity/forge/
├── __init__.py
├── __main__.py          # uvicorn entrypoint (HTTP 8300) + CLI dispatch
├── config.py            # ForgeConfig
├── app.py               # Starlette ASGI app
├── auth/                # Operator bearer + HTTP/MCP middleware
│   ├── operator_bearer.py
│   ├── middleware.py
│   ├── bootstrap.py
│   ├── login.py
│   └── mcp.py
├── dashboard/           # Forge Mode — GridViewSpec pages
├── lab/                 # Lab Mode — compiler, doc MCP, devtools
├── cli/                 # contextunity-forge status/traces/memory/events
├── data/                # BrainAdminClient gRPC wrappers
├── mcp/                 # Unified FastMCP server
└── store/               # Agent config SQLite
```

## Consolidation status (2026-06-15)

Structural workstreams WS-1–WS-8 are **complete**. Phase 8 adds functional surfaces (Librarian, review queues, evidence) on top of this service. Upstream `timeline`/`tree` grid-view-spec blocks remain optional (trace detail / agent hierarchy use `template` escape hatch today).

## Primary Skill Routing

- **New dashboard/MCP/CLI operator feature or flow** → **`acdd-feature-development`** → then `tdd` (MCP surface as needed)
- **Scaffold / structural work** → `mempalace-files-changed`
- **Typing, ContextUnit/gRPC seams, basedpyright** → `contract-boundaries` → `type-validation`
- **Security review** → `security-review` / `security-implementation`
- **Implementation loop (Red-Green after ACDD or small fix)** → `tdd`
- **Full suite / pre-push** → `test-suite`
- **Debugging** → `diagnose`

## Workflow Routing Table (Slash Commands)

- **ACDD feature loop** → [/acdd](../../.agents/workflows/acdd-feature-development.md)
- **Contract boundaries** → [/contract-boundaries](../../.agents/workflows/contract-boundaries.md)
- **Brain gRPC Client SDK** → [/brain-sdk](../../.agents/workflows/brain-sdk.md)
- **Documentation Standards** → [/documentation-standard](../../.agents/workflows/documentation-standard.md)
