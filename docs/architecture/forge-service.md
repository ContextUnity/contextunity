# ContextForge Service Architecture

ContextForge consolidates operator observability (**Forge Mode**) and developer tooling (**Lab Mode**) in one Starlette-based service. It replaces the former `services/view` (Django ContextView) and `services/workshop` (ContextWorkshop).

---

## Processes and ports

| Process | Command | Port | Role |
|---------|---------|------|------|
| HTTP dashboards | `python -m contextunity.forge` | **8300** | Starlette + GridViewSpec pages |
| MCP server | `python -m contextunity.forge mcp` | **8301** | Unified FastMCP (observability + Lab tools) |

Brain admin reads use **Brain gRPC** on `CU_BRAIN_GRPC_URL` (default `localhost:50051`) via `BrainAdminClient` — Forge does not host its own Admin gRPC servicer.

---

## Directory layout

```text
services/forge/src/contextunity/forge/
├── __main__.py              # HTTP / MCP / CLI dispatch
├── app.py                   # Starlette ASGI app
├── config.py                # ForgeConfig
├── auth/                    # Operator bearer, HTTP login, MCP gate
│   ├── operator_bearer.py
│   ├── middleware.py
│   ├── bootstrap.py
│   ├── login.py
│   └── mcp.py
├── dashboard/               # Forge Mode — observability UI
│   ├── routes.py            # HTTP routes
│   ├── host.py              # StarletteGridViewHost + SqlitePrefs
│   ├── pages/               # page_data → GridViewSpec builders
│   ├── render.py
│   └── prefs.py
├── cli/                     # contextunity-forge status|traces|memory|events
├── data/
│   └── brain_admin_client.py
├── lab/                     # Lab Mode (former workshop)
│   ├── compiler/            # Scaffolding YAML parser + codegen
│   ├── mcp/tools/           # docs, ingestion, devtools
│   └── cli.py
├── mcp/
│   ├── server.py            # FastMCP entry
│   └── tools/observability.py
└── store/
    └── agents.py            # Agent config SQLite
```

---

## Forge Mode (dashboards)

- **UI stack:** Starlette + Jinja2 + **grid-view-spec** (`GridViewSpec` → `StarletteGridViewHost`).
- **Data:** Brain Admin RPCs only (`admin:read` bearer) — no direct Postgres / no `brain_db`.
- **Routes:** index, agents, traces, events, memory, chart JSON — see `dashboard/routes.py` and route-parity tests.
- **Special pages:** `trace_detail` and `agent_hierarchy` use `template` block escape hatch until upstream `timeline` / `tree` blocks land in grid-view-spec.

---

## Lab Mode (developer tooling)

| Area | Purpose |
|------|---------|
| `lab/compiler/` | Parse scaffolding YAML, generate Python/YAML artifacts |
| `lab/mcp/tools/docs.py` | Search/read internal docs (`_doc` tenant) |
| `lab/mcp/tools/ingestion.py` | Doc refresh / cleanup (attenuated write token) |
| `lab/mcp/tools/devtools.py` | `run_ruff`, `run_tests` (stdio-only or `admin:write` over HTTP) |

Lab doc index uses Brain tenant **`_doc`** (`ForgeConfig.brain_tenant`).

---

## Authentication

Forge **never** calls `mint_service_token`. Operators authenticate via CLI:

```bash
contextunity local auth login
contextunity local up    # exports CU_FORGE_BOOTSTRAP_BEARER to Forge
```

Forge forwards the operator bearer to Brain Admin gRPC and MCP HTTP. See [operator-auth.md](../reference/operator-auth.md) and [forge-provisioning.md](../runbooks/forge-provisioning.md).

---

## MCP tool tiers

| Tier | Examples | HTTP default |
|------|----------|--------------|
| read | `search_traces`, `get_analytics_summary`, `list_tenants`, Lab doc search | allowed with `admin:read` |
| action | `run_ruff`, `run_tests`, `refresh_docs` | denied unless `admin:write` |

HTTP MCP requires bearer auth and binds `127.0.0.1` unless `FORGE_MCP_INSECURE=1`.

---

## Configuration

| Variable | Description |
|----------|-------------|
| `CU_FORGE_BOOTSTRAP_BEARER` | Operator token for Brain + dashboard |
| `CU_BRAIN_GRPC_URL` | Brain endpoint |
| `CU_PROJECT_SECRET` + `CU_LOCAL_MODE=1` | Local HMAC verification only (not minting) |
| `FORGE_HTTP_HOST` | Default `127.0.0.1`; use `0.0.0.0` in containers with `FORGE_SESSION_SECRET` |
| `FORGE_SESSION_SECRET` | Starlette session cookie signing (required for non-loopback HTTP) |
| `MCP_PORT` | MCP HTTP port (default 8301) |
| `FORGE_DATA_DIR` | SQLite agent store + grid column prefs |

---

## Golden paths

### Add a dashboard page

1. Add data builder in `dashboard/pages/builders.py` (Brain Admin RPC via `BrainAdminClient`).
2. Add `GridViewSpec` in `dashboard/pages/specs.py`.
3. Register route in `dashboard/routes.py`.
4. Extend route-parity tests in `tests/test_dashboard_route_parity.py`.

### Add an MCP observability tool

1. Implement in `mcp/tools/observability.py` (one Brain Admin RPC per tool).
2. Register in `mcp/server.py`.
3. Add smoke test in `tests/test_forge_mcp_observability_tools.py`.

### Add a Lab MCP tool

1. Add function under `lab/mcp/tools/`.
2. Register from `mcp/server.py` with correct tier (`read` vs `action`).

---

## Related docs

- [services/forge/AGENTS.md](../../services/forge/AGENTS.md)
- [services/forge/README.md](../../services/forge/README.md)
- [Consolidation plan (complete)](../../../planner/plans/complete/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md)
- [Admin tooling plan (complete)](../../../planner/plans/complete/forge/H-forge-dashboard-admin-tooling-unification-brain-admin-mcp-cli-auth.md)
