# ContextUnity

> Modular AI ecosystem for building autonomous digital entities with memory, agency, and integration into physical/digital spaces.

## Architecture

```
contextunity/
├── services/               # Core services (uv workspace members)
│   ├── contextcore/        # The Kernel — shared types, gRPC contracts, tokens
│   ├── contextbrain/       # Knowledge — vector store, graph, memory
│   ├── contextrouter/      # Reasoning — AI gateway, agent orchestrator, RAG
│   ├── contextcommerce/    # Domain — PIM, commerce agents
│   ├── contextworker/      # Action — Temporal job runner
│   ├── contextshield/      # Security — firewall, PII masking
│   ├── contextzero/        # Privacy — anonymization, personas
│   ├── contextview/        # Frontend — real-time AI interface
│   ├── contextspatial/     # Immersive — VR/AR, spatial data
│   └── contextworkshop/    # IDE — visual agent builder
├── docs/                   # Doc sites (Astro) + ecosystem .md; landing: docs/unity/; service ref: services/*/*-fulldoc.md
├── plans/                  # All implementation plans (by theme); see plans/readme.md
├── tests/                  # Integration tests
├── infrastructure/         # Deploy, Docker, run scripts (replaces deploy/ + scripts/)
├── rules/                  # Shared linting/quality rules
└── pyproject.toml          # uv workspace root
```

## Quick Start

```bash
# Install all services
uv sync

# Install specific service
uv sync --package contextrouter

# Run tests for a service
uv run --package contextbrain pytest

# Run a service
uv run --package contextrouter contextrouter serve
```

## Security & Key Management

ContextUnity enforces Zero-Trust per-project token isolation and **Manifest-Driven Capability Stripping** (ABAC). At runtime, `ContextRouter` dynamically attenuates token permissions for every LangGraph node execution based strictly on project manifest requirements.

Keys are minted via the `contextcore.cli.mint` module, which is available in any environment where ContextUnity or its SDK is installed!

```bash
# Generate Open-Source Project HMAC Secret 
python -m contextcore.cli.mint hmac

# Generate Enterprise Shield Master Key (SQLite encryption)
python -m contextcore.cli.mint shield

# Generate Redis Encryption Key (for Router/Brain/Worker)
python -m contextcore.cli.mint redis
```
*(If you are working inside the monorepo, you can use `mise run mint-hmac`, `mise run mint-shield`, `mise run mint-redis` shortcuts).*

## Services are Agnostic

All business logic lives in **project repositories**, not here.
Services provide infrastructure, protocols, and AI capabilities.

### Projects (separate repositories)
- Project repositories live under `cu-projects/` and integrate through service APIs.
- Keep all project-specific business logic, taxonomy content, and deployment behavior in project repos only.

## Communication Protocol

All services communicate via **gRPC** using the **ContextUnit** protocol.
Proto definitions: `services/contextcore/protos/`

## License

Proprietary — ContextUnity © 2024-2026
