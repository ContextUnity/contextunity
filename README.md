# ContextUnity

> Modular AI ecosystem for building autonomous digital entities with memory, agency, and robust security isolation.

## Architecture

```
contextunity/
├── packages/               # Foundational libraries (pip-installable)
│   └── core/               # The Kernel — shared types, ContextUnit protocol, tokens
├── extensions/             # Domain-specific modules
│   ├── commerce/           # E-Commerce PIM, harvester pipelines, matching
│   ├── django-grid/        # AG Grid extensions for Django
│   └── spatial/            # Outer-world interactions (Voice, Geo, VR) [Planned]
├── services/               # Core services (uv workspace members)
│   ├── brain/              # Knowledge — vector store, taxonomy, entity memory
│   ├── router/             # Reasoning — AI gateway, agent orchestrator, RAG
│   ├── worker/             # Action — Temporal/Huey job runner
│   ├── shield/             # Security — AI Firewall, policy engine, PII masking
│   ├── zero/               # Privacy — anonymization, dynamic personas
│   ├── view/               # Frontend — observability dashboard, Langfuse tracing
│   └── workshop/           # DevOps and deployment pipelines [Planned]
├── docs/                   # Canonical documentation (Astro framework)
│   └── plans/              # Implementation plans (single source of truth)
├── tests/                  # Monorepo integration tests
├── infrastructure/         # Deployment (Ansible) and environment configurations
└── pyproject.toml          # uv workspace root
```

## Quick Start
Built on `uv` workspaces.

```bash
# Install all dependencies across the monorepo
uv sync

# Install standard dependencies and start a service
uv run --package contextunity-router contextrouter serve
```

## Security & Key Management

ContextUnity enforces Zero-Trust per-project token isolation and **Manifest-Driven Capability Stripping** (ABAC). At runtime, `ContextRouter` dynamically attenuates token permissions for every LangGraph node execution based strictly on project manifest requirements.

Keys are minted via the `contextunity.core` CLI:

```bash
# Generate Open-Source Project HMAC Secret 
mise run mint-hmac

# Generate Enterprise Shield Master Key (SQLite encryption)
mise run mint-shield

# Generate Redis Encryption Key (for Router/Brain/Worker)
mise run mint-redis
```

## Service Philosophy 

**All business logic lives in project repositories.**
Services provide infrastructure, protocols, and raw AI capabilities.

### Projects (`cu-projects/`)
Project repositories (external to this monorepo) integrate with the ContextUnity core through isolated manifests. Keep all deployment behavior, project-specific business logic, and custom taxonomy content in the client repositories.

**Manifests** use strict Pydantic (`ContextUnityProject`): project-authored graphs use `template: local` with namespaced `tool_binding` values (`federated:…`, `platform:…`); federated BiDi tools are registered from template nodes plus `toolkits:`, not from a removed graph-level `federated_tools` block. See `docs/plans/router/high_manifest_tools_contract.md` and the docs site Router pages.

## Execution & Communication

All services communicate strictly via **gRPC** using the **ContextUnit** protocol.
Compiled Protobuf contracts are maintained in `packages/core/src/contextunity/core/protos/`.

## License

Proprietary — ContextUnity © 2024-2026
