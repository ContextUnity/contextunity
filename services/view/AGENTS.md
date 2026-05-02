# ContextView — Agent Instructions

Observability Dashboard: Django admin UI, gRPC AdminService, MCP diagnostic tools, trace inspection, memory browsing, and system analytics.

**License**: Paid Commercial Enterprise Service 🔒

## Entry & Execution
- **Workspace**: `services/view/`
- **Run**: `uv run python manage.py runserver 0.0.0.0:8300` (or `mise run view`)
- **Migrate**: `uv run python manage.py migrate`
- **Tests**: `uv run --package contextunity-view pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/view/
├── __init__.py
├── apps.py                  # Django app config
├── admin.py                 # Django admin registration
├── models.py                # Agent model (Django ORM)
│
├── api/                     # Client SDK
│   ├── admin_client.py      # AdminClient (gRPC wrapper)
│   └── admin_token.py       # Admin token management
│
├── service/                 # gRPC AdminService
│   ├── admin_service.py     # AdminService (18+ RPCs)
│   ├── server.py            # gRPC server setup
│   └── interceptors.py      # ViewPermissionInterceptor (admin:read/write)
│
├── core/
│   ├── brain_token.py       # Brain token utilities
│   └── endpoints.py         # Service endpoint helpers
│
├── data/                    # Data access layer
│   ├── brain_client.py      # BrainDataClient (gRPC → Brain)
│   ├── multi_brain_client.py # Multi-tenant Brain client
│   ├── aggregations.py      # Data aggregation helpers
│   ├── async_helpers.py     # Async utilities
│   └── brain_db/            # Database query helpers
│       ├── agents.py        # Agent queries
│       ├── analytics.py     # Analytics queries
│       ├── episodes.py      # Episode queries
│       ├── knowledge.py     # Knowledge queries
│       ├── traces.py        # Trace queries
│       ├── schemas.py       # Query schemas
│       └── helpers.py       # DB helpers
│
├── dashboard/               # Django template views
│   ├── apps.py              # Dashboard app config
│   ├── urls.py              # URL routing
│   ├── templatetags/
│   │   └── brain_filters.py # Custom template filters
│   └── views/
│       ├── index.py         # Dashboard homepage
│       ├── agents.py        # Agent management views
│       ├── charts.py        # Chart data endpoints
│       ├── events.py        # Event log views
│       ├── memory.py        # Memory browsing views
│       └── traces/
│           ├── search.py    # Trace search/list
│           └── detail.py    # Trace detail view
│
├── mcp/                     # MCP diagnostic tools
│   └── server.py            # FastMCP server (7+ tools)
│
├── analytics/               # System analytics
│   ├── analytics_agent.py   # Analytics aggregation
│   └── error_detector.py    # Error pattern detection
│
├── healing/                 # Self-healing
│   ├── service_healer.py    # Automated service recovery
│   └── code_fixer.py        # Code fix suggestions
│
├── monitoring/
│   └── notification_handler.py  # Notification logic
│
├── management/commands/
│   └── seed_agents.py       # Seed default agent configs
│
└── migrations/              # Django migrations
```

## Strict Boundaries
- **Django Templates ONLY**: No heavy frontend frameworks (React/Vue). Use standard Django template rendering with partial includes (`_design_components.html`).
- **AdminService proto**: Changes to gRPC definitions must map to `packages/core/protos/admin.proto`. Proto is append-only.
- **Two-Layer Security**: `ViewPermissionInterceptor` (RPC-level) + `_require_admin()` (handler-level defense-in-depth).
- **Read/Write Split**: `admin:read` for queries, `admin:write` for mutations (UpdateAgentPermissions, TriggerSelfHealing, etc.).
- **Data Sources**: Agent configs → Django DB. Traces/episodes/facts → Brain via `BrainDataClient`. Health → direct gRPC to services.

## gRPC AdminService RPCs

| Category | RPCs |
|----------|------|
| **Agents** | ListAgents, GetAgentConfig, UpdateAgentPermissions, UpdateAgentTools, GetAgentActivity |
| **Traces** | GetTraceDetails, SearchTraces, GetTraceChainOfThought, GetTraceLangfuse |
| **Memory** | GetMemoryStats, GetMemoryLayerStats, BrowseMemory |
| **Health** | GetServiceHealth, GetServiceMetrics, CheckServiceConnectivity |
| **Analytics** | GetSystemAnalytics, GetErrorAnalytics |
| **Healing** | DetectSystemErrors, TriggerSelfHealing, GetHealingStatus |

## MCP Tools (7 tools)

| Tool | Description |
|------|-------------|
| `get_recent_traces` | Recent agent execution traces |
| `get_trace_stats` | Trace statistics per tenant |
| `get_episode_stats` | Episode/memory statistics |
| `get_recent_episodes` | Recent memory episodes |
| `list_agents` | List all agent configurations |
| `get_agent_detail` | Get agent config by ID |
| `brain_search` | Semantic search in Brain |

## Configuration

| Variable | Description |
|----------|-------------|
| `DJANGO_SETTINGS_MODULE` | `config.settings` |
| `CU_BRAIN_GRPC_URL` | Brain gRPC endpoint |
| `LANGFUSE_HOST` | Langfuse instance URL |
| `LANGFUSE_PROJECT_ID` | Langfuse project ID |

## Golden Paths

### Adding a Dashboard View
1. Create view in `dashboard/views/myview.py`
2. Add URL pattern in `dashboard/urls.py`
3. Create template in `templates/dashboard/myview.html`
4. Use template includes for modularity (partial `_*.html` files)
5. No React/Vue — Django templates only

### Adding an AdminService RPC
1. Add to `admin.proto` in `packages/core/protos/` — append only
2. Run `uv run python scripts/build_protos.py`
3. Implement handler in `service/admin_service.py`
4. Add permission to `RPC_PERMISSION_MAP` in `service/interceptors.py`
5. Add `_require_admin()` call in handler for defense-in-depth

### Adding an MCP Tool
1. Add tool function in `mcp/server.py` with `@mcp.tool()` decorator
2. Use `BrainDataClient` or Django ORM for data access
3. Return structured data (dicts/lists)

### Seeding Agent Configs
```bash
uv run python manage.py seed_agents
```

## Further Reading
- [Astro Docs: ContextView](../../docs/website/src/content/docs/view.mdx)
- [View Operations Skill](../../.agents/skills/contextunity-view-internals/SKILL.md)
- [View Template Debug Skill](../../.agents/skills/django-template-debug/SKILL.md)
