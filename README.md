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
