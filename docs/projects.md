# ContextUnity Projects

updated: 2026-02-14
status: active

## Model

ContextUnity separates **shared services** (the platform) from **projects** (domain applications).

- Shared services (Brain, Router, Worker, Commerce) provide the common AI runtime
- Projects live in `~/Projects/cu-projects/` **outside** the monorepo
- Projects integrate via gRPC + `contextcore` SDK — never import service internals
- Each project has an `ai` optional dependency on `contextcore` — works without AI too

## Quick Start

### 1. Scaffold a New Project

```bash
# From monorepo root
.agent/skills/new_project/scripts/scaffold.sh my_project my_tenant
cd ~/Projects/cu-projects/my_project
uv sync --extra ai
mise run migrate
mise run serve
```

### 2. Or Connect Manually

```bash
# pyproject.toml
[project.optional-dependencies]
ai = ["contextcore"]

[tool.uv.sources]
contextcore = { path = "../../contextunity/services/contextcore", editable = true }
```

```bash
uv sync --extra ai
```

## Standard Service Ports

| Service | Port | Protocol | Env Variable |
|---------|------|----------|-------------|
| Router  | 50050 | gRPC | `CONTEXTROUTER_URL` |
| Brain   | 50051 | gRPC | `CONTEXT_BRAIN_URL` |
| Worker  | 50052 | gRPC | `CONTEXT_WORKER_URL` |

## Integration Patterns

### Pattern A: Router Dispatch (AI + Tools)

Register tools at startup, dispatch messages for AI execution:

```python
# Registration (apps.py or startup hook)
from contextcore import context_unit_pb2, router_pb2_grpc, create_channel_sync
from contextcore.tokens import ContextToken
from contextcore.token_utils import create_grpc_metadata_with_token

token = ContextToken(
    token_id="myproject-service",
    permissions=("tools:register:my_tenant",),  # Tenant-specific (preferred over generic tools:register)
    allowed_tenants=("my_tenant",),               # Layer A: tenant binding
)
metadata = create_grpc_metadata_with_token(token)

payload = {
    "project_id": "my_tenant",
    "tools": [{
        "name": "execute_my_sql",
        "type": "sql",
        "config": {"database_url": DATABASE_URL, "read_only": True},
    }],
    "graph": {
        "name": "my_tenant",
        "template": "sql_analytics",
        "config": {"planner_prompt": SYSTEM_PROMPT},
    },
}

channel = create_channel_sync(ROUTER_URL)
stub = router_pb2_grpc.RouterServiceStub(channel)
```

```python
# Dispatch (views.py)
from google.protobuf.json_format import MessageToDict

token = ContextToken(
    token_id="myproject-service",
    permissions=(
        "dispatcher:execute",
        "tool:execute_my_sql",  # Specific permission (preferred over tool:*; wildcard logs warning)
        "brain:read",
        "brain:write",
    ),
    allowed_tenants=("my_tenant",),
)

unit = context_unit_pb2.ContextUnit()
unit.payload.update({
    "tenant_id": "my_tenant",
    "messages": [{"role": "user", "content": "Show orders this week"}],
    "allowed_tools": ["execute_my_sql"],
    "model_key": "openai/gpt-5-mini",     # Model ID, NOT API key
})

response = stub.ExecuteDispatcher(unit, metadata=metadata, timeout=180)
result = MessageToDict(response.payload)  # MUST use MessageToDict, not dict()
```

### Pattern B: Brain SDK (Knowledge Store)

```python
from contextcore import BrainClient

brain = BrainClient(host="localhost:50051")

# Search
results = await brain.search(tenant_id="my_tenant", query_text="...", limit=10)

# Upsert
item_id = await brain.upsert(tenant_id="my_tenant", content="...", source_type="document")
```

### Pattern C: Direct gRPC (Advanced)

```python
from contextcore import ContextUnit, brain_pb2_grpc, context_unit_pb2, create_channel

channel = create_channel("localhost:50051")
stub = brain_pb2_grpc.BrainServiceStub(channel)

unit = ContextUnit(
    payload={"tenant_id": "default", "query_text": "test", "limit": 10},
    provenance=["my_project:search"],
)

async for resp_pb in stub.Search(unit.to_protobuf(context_unit_pb2)):
    result = ContextUnit.from_protobuf(resp_pb)
    print(result.payload)

await channel.close()
```

## Token Permissions Reference

| Operation | Required Permissions | Notes |
|---|---|---|
| Register tools | `tools:register:{tenant}` | Preferred; use `tools:register` only for admin |
| Open stream | `stream:executor` | For ToolExecutorStream bidi SQL execution |
| Dispatch (AI execution) | `dispatcher:execute`, `tool:{name}`, `brain:read` | Specific tool permission (not wildcard!) |
| Brain search | `brain:read` | |
| Brain write | `brain:read`, `brain:write` | |

> **Security model (Three-Layer):** See `docs/security_architecture.md` for full details.
> `tool:*` wildcard works but logs a warning — use specific `tool:{name}` in production.

## Active Projects

| Project | Location | Description | Status |
|---------|----------|-------------|--------|
| **NSZU** (ContextMed) | `cu-projects/nszu/` | Hospital report analyst with SQL chat | ✅ Production |
| **Traverse** | `cu-projects/traverse/` | E-commerce with AI harvester | ✅ Production |
| **Pink Pony** | `cu-projects/pinkpony/` | AI news agency | ✅ Production |

## Project Structure Convention

```
cu-projects/<name>/
├── src/                  # Application code
│   ├── <project>/        # Django project (settings, urls, wsgi)
│   ├── chat/             # AI chat app (apps.py, views.py, prompts.py)
│   └── manage.py
├── AGENTS.md             # Agent guidelines
├── .agent/skills/        # Project-specific skills
├── pyproject.toml        # Dependencies (contextcore as optional ai extra)
├── example.env           # Template (safe to commit)
├── .env                  # Active config (gitignored)
├── mise.toml             # Task runner (serve, migrate, lint, test)
├── docker-compose.yml    # Local services (PostgreSQL, Redis)
└── deploy/               # Production deployment configs
```

## Common Mistakes

| Mistake | Fix |
|---------|-----|
| API keys only in Router's `.env` | Project API keys go in **project's** `.env` — synced to Shield at startup |
| `rlm_api_key` in gRPC payload | **Never pass keys in payloads.** Router resolves from Shield → env fallback |
| `dict(response.payload)` | Use `MessageToDict(response.payload)` |
| `from contextcore.sdk import BrainClient` | Use `from contextcore import BrainClient` |
| `timeout=60` for dispatch | Use **120–180s** for multi-iteration ReAct agents |
| `tool:*` wildcard in production | Use specific `tool:execute_my_sql` — wildcard logs a warning |
| Missing tool permission in dispatch token | Security guard blocks all tool calls — PermissionError |
| `tools:register` (generic) | Use `tools:register:{tenant}` — specific scoped permission |
| Forgetting ToolExecutorStream | SQL tools return error if the bidi stream is not open |
| `contextcore` as main dep | Use optional `ai` extra — project works without AI |
| Not filtering `allowed_tools` | LLM sees all 20+ tools and gets confused |
| `grpc.insecure_channel()` directly | Use `create_channel_sync()` from `contextcore.grpc_utils` — TLS-aware |

## Special Deployments

- **PII-sensitive projects** (e.g., NSZU) use two-database architecture:
  clean DB (real data, LLM-forbidden) + anonymized DB (LLM-accessible)
- **Multi-tenant projects** use `tenant_id` for data isolation in shared services
- **Project-specific Temporal workflows** register via Worker agent registry

## References

- Architecture: `docs/architecture.md`
- Deployment: `docs/deployment.md`
- New project guide: `.agent/skills/new_project/SKILL.md`
- Scaffold script: `.agent/skills/new_project/scripts/scaffold.sh`
- Plans: `plans/readme.md`
