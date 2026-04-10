# ContextView — Agent instructions

Observability pane: Django-based Admin UI, gRPC orchestration admin, MCP diagnostic tools, Langfuse telemetry, and System Topography.

**License Context**: This service operates under the **Paid Commercial Enterprise Service 🔒**.

## Navigation & Entry
- **Workspace**: `services/view/`
- **Application Execution**: standard Django commands (`uv run python manage.py runserver`).
- **Tests**: run `uv run --package contextunity-view pytest` from the monorepo root.

## Architecture Context (Current Code State)
- **Dashboard (`src/contextunity/view/dashboard/`)**: The core visual layer built around Django templates containing logic for tracing (`traces.py`), memory (`memory.py`), configuration charts (`charts.py`), and a master index.
- **Admin gRPC API (`src/contextunity/view/contextunity/api/`)**: Provides the `AdminClient` and `AdminService` connecting ContextView to Router/Brain metrics.
- **Analytics & Healing (`src/contextunity/view/contextunity/analytics/`, `healing/`)**: Modules providing active node diagnostics and error pattern aggregations across the mesh.
- **MCP Server (`src/contextunity/view/contextunity/mcp/`)**: FastMCP-based diagnostic tools available over stdio streams intended for external LLM agents to fetch `get_recent_traces`, `check_subagent_status`, etc.

## Documentation Strategy
When modifying or extending this service, update documentation strictly across these boundaries:
1. **Technical Specifications**: `services/view/contextview-fulldoc.md`. Document any newly added Django models or gRPC endpoints here.
2. **Public Website**: `docs/website/src/content/docs/view/`. Target observability workflows here.
3. **Plans & Architecture**: `plans/view/`.

## Rules specific to ContextView
- **Do not introduce heavy frontend frameworks** (React/Vue) — ContextView uses standard Django template rendering relying on clean HTML/Vanilla CSS integrations (`includes/_design_components.html`).
- Changes touching `AdminService` gRPC definitions must map back to their proto bounds located in `packages/core/protos/admin.proto`.


## AI Agent Rules (`rules/`)
ContextUnity uses strict AI assistant rules. You **MUST** review and adhere to the following rule files before modifying this service:
- `rules/global-rules.md` (General ContextUnity architecture and boundaries)
