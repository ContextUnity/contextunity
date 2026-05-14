# ContextUnity Architecture

updated: 2026-02-14
status: active

## Core Model

ContextUnity is a modular AI service mesh built on the **Mind / Memory / Hands** metaphor:

| Metaphor | Service | Responsibility |
|----------|---------|----------------|
| **Kernel** | `contextunity.core` | Shared types, ContextUnit protocol, gRPC contracts, token primitives |
| **Mind** | `contextunity.router` | AI Gateway — LangGraph agent orchestration, multi-model routing, plugin system |
| **Memory** | `contextunity.brain` | Semantic memory — vector storage, knowledge graph, taxonomy, gRPC service |
| **Hands** | `contextunity.worker` | Durable execution — Temporal workflows, schedules, agent registry |
| **Platform** | `contextunity.commerce` | Product intelligence — Django Oscar PIM, harvester, catalog management |
| **Security** | `contextunity.shield` | AI Firewall, policy engine, compliance, audit trail, signing backends |
| **Privacy** | `contextunity.zero` | PII anonymization, persona engine, privacy proxy |
| **Dashboard** | `contextunity.view` | Admin UI, MCP server (20+ tools), agent config, observability |
| **Geo** | `contextunity.spatial` | Geospatial intelligence (planned) — `extensions/spatial/` |
| **DevOps** | `contextunity.workshop` | CI/CD pipelines, deployment automation (planned) |

## Communication

All inter-service communication uses **gRPC** with the **ContextUnit** protocol.
Capability-based access control via **ContextToken** (see `docs/website/src/content/docs/core/security-scope.md`).

```
┌──────────────┐    gRPC     ┌──────────────┐    gRPC     ┌──────────────┐
│  Router      │────────────▶│    Brain     │────────────▶│   Worker     │
│  (Mind)      │◀────────────│  (Memory)    │◀────────────│  (Hands)     │
└──────────────┘ ContextUnit └──────────────┘ ContextUnit └──────────────┘
       │                            │                            │
       ▼                            ▼                            ▼
 ┌───────────┐              ┌───────────┐              ┌───────────┐
 │  Shield   │              │ Commerce  │              │   View    │
 │(Security) │              │(Platform) │              │(Dashboard)│
 └───────────┘              └───────────┘              └───────────┘
```

## Boundaries and Principles

- **Shared services** (Brain, Router, Worker) start once and serve multiple projects
- **Tenant isolation** enforced by tenant-aware data access (schema or RLS)
- **Security checks** happen at service boundaries via ContextToken
- **Projects** integrate via gRPC SDK auto-discovery (via `REDIS_URL` / `REDIS_SECRET_KEY`), with fallback to environment overrides (`CU_BRAIN_GRPC_URL`, etc.)
- **Configuration** flows through Pydantic settings — no direct `os.environ` (enforced by cu.core-rules)
- **400-Line Code Scale** — modules exceeding 400 lines must be refactored into subpackages

## Key Protocols

### ContextUnit

Universal data envelope for all inter-service communication:

```protobuf
message ContextUnit {
  string content = 1;
  map<string, string> metadata = 2;
  string media_type = 3;
  repeated string tags = 4;
}
```

### ContextToken

Capability-based access token with signing, delegation chains, and instant revocation.
Full specification: `docs/website/src/content/docs/core/security-scope.md`.

## Configuration Stack

```
Environment Variables (highest priority)
    ↓
.env file (service root)
    ↓
TOML config (settings.toml)
    ↓
Pydantic model defaults (lowest priority)
```

Each service defines its own config model extending `SharedConfig` from contextunity.core.

## Licensing

| Component | License |
|-----------|---------|
| core, router, brain, worker | Apache 2.0 |
| shield, commerce, view, zero | Commercial |

## References

- Deployment: `docs/deployment.md`
- Documentation index: `docs/README.md`
- Core security scope: `docs/website/src/content/docs/core/security-scope.md`
- Router docs: `docs/website/src/content/docs/router/`
- Service quickstarts and agent contracts: `services/<name>/README.md` and `services/<name>/AGENTS.md`
