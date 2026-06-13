# ContextForge — Agent Instructions

Consolidated observability (Forge Mode dashboards) and Lab tooling for ContextUnity.
Merges `services/view` (ContextView) and `services/workshop` (ContextWorkshop) into one
Starlette-based service with a unified FastMCP process.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)
**Operator auth:** [docs/reference/operator-auth.md](../../docs/reference/operator-auth.md)
**Consolidation plan:** [H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md](../../planner/plans/active/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md)

## Ports

| Process | Port | Protocol |
|---------|------|----------|
| HTTP (Starlette / uvicorn) | **8300** | HTTP/1.1, ASGI |
| MCP server | **8301** | FastMCP streamable-http / SSE |
| Admin gRPC | **50056** | gRPC |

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

1. **`python -m contextunity.forge`** — Starlette ASGI on port 8300 + Admin gRPC on 50056.
2. **`python -m contextunity.forge mcp`** (or `contextunity-forge mcp`) — standalone FastMCP
   server on port 8301.

The MCP server is **never** spawned inside the ASGI worker lifecycle (avoids the View
`AppConfig.ready()` anti-pattern — see S7 in the security audit).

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

4. **Lab doc-index tenant is `_doc`** (Phase 0 Decision #1) — not `forge`, not `workshop`.
   `ForgeConfig.brain_tenant` default will be changed to `_doc` (tracked in WS-1 follow-up).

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
├── __main__.py          # uvicorn entrypoint (HTTP 8300)
├── config.py            # ForgeConfig
├── app.py               # Starlette ASGI app
├── auth/                # Operator bearer + HTTP middleware
│   ├── operator_bearer.py
│   ├── middleware.py
│   ├── bootstrap.py
│   └── login.py
├── dashboard/           # Forge Mode (was services/view) — WS-3 + WS-4
├── lab/                 # Lab Mode (was services/workshop) — WS-2
├── data/                # BrainAdminClient gRPC wrappers — WS-8
├── mcp/                 # Unified FastMCP server — WS-2 + WS-3
├── service/             # Admin gRPC servicer — WS-3
└── store/               # Agent config SQLite — WS-5
```

## Workstream Status

| WS | Title | Status |
|----|-------|--------|
| WS-1 | Scaffold | **active** |
| WS-2 | Fold Lab Mode (workshop) | planned |
| WS-3 | Forge Mode on Starlette | planned |
| WS-4 | grid-view-spec migration | **done** (timeline/tree blocks deferred upstream) |
| WS-5 | Drop Django | planned |
| WS-6 | Infra + compatibility | planned |
| WS-7 | Security / Shield / MCP hardening | in progress |
| WS-8 | Brain Admin RPC | planned |
| WS-9 | Fail-closed bootstrap (platform) | planned |

## Primary Skill Routing

- **Scaffold / structural work** → `mempalace-files-changed`
- **Typing, ContextUnit/gRPC seams, basedpyright** → `contract-boundaries` → `type-validation`
- **Security review** → `security-review`
- **Feature implementation** → `tdd`
- **Debugging** → `diagnose`

## Workflow Routing Table (Slash Commands)

- **Contract boundaries** → [/contract-boundaries](../../.agents/workflows/contract-boundaries.md)
- **Brain gRPC Client SDK** → [/brain-sdk](../../.agents/workflows/brain-sdk.md)
- **Documentation Standards** → [/documentation-standard](../../.agents/workflows/documentation-standard.md)
