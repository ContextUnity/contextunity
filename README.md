# ContextUnity

> Modular AI ecosystem for building autonomous digital entities with memory, agency, and robust security isolation.

## Architecture

```
contextunity/
├── packages/               # Foundational libraries (uv workspace)
│   ├── core/               # Kernel — ContextUnit, tokens, gRPC protos, SDK clients
│   └── cli/                # ContextCLI — local stack orchestration
├── services/               # Core platform services
│   ├── router/             # Agent orchestration — LangGraph, tools, privacy
│   ├── brain/              # Knowledge — vectors, taxonomy, episodic memory
│   ├── worker/             # Durable workflows — Temporal + Huey
│   ├── shield/             # Enterprise security — firewall, tokens, secrets
│   ├── view/               # Observability dashboard (Django + Admin gRPC)
│   └── workshop/           # DX — MCP devtools, YAML compiler, scaffolding
├── extensions/             # Domain modules
│   ├── commerce/           # Django PIM, harvester, product matching
│   ├── rag/                # HTTP/Telegram chat gateway
│   └── spatial/            # Geospatial scaffold (planned)
├── types/django/           # Shared pyright baseline + Django/Oscar stubs
├── website/                # Public docs (Astro Starlight) — cu.core.dev
├── docs/                   # Canonical architecture & agent workflows
└── pyrightconfig.json      # Single strict basedpyright gate (0/0)
```

## Quick start

Built on **uv** workspaces (Python **3.13+**).

```bash
uv sync
./scripts/install-hooks.sh

# Quality gate (ruff + basedpyright + staged pytest):
uv run pre-commit run quality-gate --all-files

# Start Router (example):
uv run --package contextunity-router contextrouter serve
```

**Documentation:** [website/](website/) (local: `cd website && pnpm dev`) · [docs/architecture/type-boundaries.md](docs/architecture/type-boundaries.md) · [docs/development/release.md](docs/development/release.md)

## Security & key management

ContextUnity enforces zero-trust per-project token isolation and **manifest-driven capability stripping** (ABAC). Router attenuates token permissions per LangGraph node from the project manifest. In Shield mode, canonical prompts live in Shield and are fetched at execution time through project-qualified node tokens.

```bash
mise run mint-hmac      # Open-source HMAC dev secret
mise run mint-shield      # Enterprise Shield master key
mise run mint-redis       # Redis encryption key
```

## Service philosophy

**Business logic lives in project repositories.** Services provide infrastructure, protocols, and raw AI capabilities. Projects integrate via `contextunity.project.yaml` (graphs with `template: local`, namespaced `tool_binding`, federated toolkits).

## Execution & communication

All services communicate via **gRPC** using the **ContextUnit** envelope. Protobuf sources: `packages/core/protos/` — regenerate with `uv run python scripts/build_protos.py`.

## License

Proprietary — ContextUnity © 2024-2026 (Core/Router/Brain/Worker/Workshop: Apache 2.0 where marked in package `LICENSE.md`)
