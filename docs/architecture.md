# ContextUnity Architecture

updated: 2026-02-14
status: active

## Core Model

ContextUnity is a modular AI service mesh built on the **Mind / Memory / Hands** metaphor:

| Metaphor | Service | Responsibility |
|----------|---------|----------------|
| **Kernel** | `contextcore` | Shared types, ContextUnit protocol, gRPC contracts, token primitives |
| **Mind** | `contextrouter` | AI Gateway — LangGraph agent orchestration, multi-model routing, plugin system |
| **Memory** | `contextbrain` | Semantic memory — vector storage, knowledge graph, taxonomy, gRPC service |
| **Hands** | `contextworker` | Durable execution — Temporal workflows, schedules, agent registry |
| **Platform** | `contextcommerce` | Product intelligence — Django Oscar PIM, harvester, catalog management |
| **Security** | `contextshield` | AI Firewall, policy engine, compliance, audit trail, signing backends |
| **Privacy** | `contextzero` | PII anonymization, persona engine, privacy proxy |
| **Dashboard** | `contextview` | Admin UI, MCP server (20+ tools), agent config, observability |
| **Geo** | `contextspatial` | Geospatial intelligence (planned) |
| **DevOps** | `contextworkshop` | CI/CD pipelines, deployment automation (planned) |

## Communication

All inter-service communication uses **gRPC** with the **ContextUnit** protocol.
Capability-based access control via **ContextToken** (see `docs/security_architecture.md`).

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
- **Projects** integrate via gRPC SDK auto-discovery (via `REDIS_URL` / `REDIS_SECRET_KEY`), with fallback to environment overrides (`CONTEXTBRAIN_GRPC_URL`, etc.)
- **Configuration** flows through Pydantic settings — no direct `os.environ` (enforced by contextcore-rules)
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
Full specification: `docs/security_architecture.md`.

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

Each service defines its own config model extending `SharedConfig` from contextcore.

## Licensing

| Component | License |
|-----------|---------|
| contextcore, contextrouter, contextbrain, contextworker | Apache 2.0 |
| contextcommerce, contextzero, contextview | Apache 2.0 |
| contextshield | Commercial |

## References

- Plans & roadmap: `plans/readme.md`
- Deployment: `docs/deployment.md`
- Projects: `docs/projects.md`
- Security: `docs/security_architecture.md`
- Service reference: `services/<name>/<name>-fulldoc.md`
- Vision & ecosystem: `docs/unity/ecosystem.md`
- Repositories: `docs/unity/repositories.md`
