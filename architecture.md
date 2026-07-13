# ContextUnity Architecture

updated: 2026-06-25
status: active

## Core Model

ContextUnity is a modular AI service mesh built around Router, Brain, Worker, Shield, Forge, and domain extensions.

| Layer | Service | Responsibility |
|-------|---------|----------------|
| **Kernel** | `contextunity.core` | Shared types, ContextUnit protocol, gRPC contracts, token primitives |
| **CLI** | `contextunity.cli` | Local stack orchestration, auth bootstrap, developer commands |
| **Mind** | `contextunity.router` | AI Gateway, LangGraph orchestration, multi-model routing, tool execution |
| **Memory** | `contextunity.brain` | Semantic memory, vector storage, knowledge graph, taxonomy, gRPC service |
| **Hands** | `contextunity.worker` | Durable execution, Temporal workflows, schedules, agent registry |
| **Security** | `contextunity.shield` | AI firewall, policy engine, compliance, audit trail, signing backends |
| **Operations** | `contextunity.forge` | Starlette dashboard, FastMCP tools, Brain Admin observability |
| **Platform** | `contextunity.commerce` | Django Oscar PIM, harvester, catalog management |
| **Knowledge App** | `contextunity.rag` | Router-backed chat and Telegram gateway |
| **Geo** | `contextunity.spatial` | Geospatial extension scaffold |

## Communication

All inter-service communication uses **gRPC** with the **ContextUnit** protocol.
Capability-based access control uses **ContextToken** (see `website/src/content/docs/core/security-scope.md`).

```text
       Brain                    Router                    Worker
        |                         |                         |
        v                         v                         v
      Shield                   Commerce                   Forge
    (Security)                (Platform)                (Dashboard)
```

## Boundaries and Principles

- **Shared services** (Brain, Router, Worker) start once and serve multiple projects.
- **Tenant isolation** is enforced by tenant-aware data access (schema or RLS).
- **Security checks** happen at service boundaries via ContextToken.
- **Projects** integrate via gRPC SDK auto-discovery (`REDIS_URL` / `REDIS_SECRET_KEY`) with env override fallback (`CU_BRAIN_GRPC_URL`, etc.).
- **Configuration** flows through Pydantic settings; service code must not read raw `os.environ`.
- **400-Line Code Scale**: modules exceeding 400 lines must be refactored into subpackages.
- **Local / production parity**: one public contract (SDK, payloads, tools); backends may differ (SQLite vs Postgres, Huey/CLI vs Temporal, HMAC vs production crypto). See [docs/architecture/local-prod-parity.md](docs/architecture/local-prod-parity.md).

## Key Protocols

### ContextUnit

Universal data envelope for inter-service communication:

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
Full specification: `website/src/content/docs/core/security-scope.md`.

## Configuration Stack

```text
Environment Variables (highest priority)
    -> .env file (service root)
    -> TOML config (settings.toml)
    -> Pydantic model defaults (lowest priority)
```

Each service defines its own config model extending `SharedConfig` from `contextunity.core`.

## Licensing

| Component | License |
|-----------|---------|
| core, cli, router, brain, worker, forge, commerce | Apache 2.0 |
| shield | Commercial |

## References

- Deployment: `infrastructure/deployment.md`
- Architecture docs: `docs/architecture/`
- Website docs: `website/src/content/docs/`
- Core security scope: `website/src/content/docs/core/security-scope.md`
- Router docs: `website/src/content/docs/router/`
- Service quickstarts and agent contracts: `services/<name>/README.md` and `services/<name>/AGENTS.md`
