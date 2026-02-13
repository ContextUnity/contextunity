# AGENTS.md — ContextUnity Monorepo

## What Is This?
ContextUnity is a modular AI ecosystem. This monorepo contains all core infrastructure services.
Business logic lives in separate project repositories (traverse, pinkpony, nszu-report-analyst).

## Services Map

| Service | Role | Dependencies | Key Skills |
|---------|------|-------------|------------|
| **contextcore** | Kernel — types, gRPC contracts, tokens | — (none) | `contextcore` |
| **contextbrain** | Knowledge — vector store, graph, memory | contextcore | `brain_ops`, `brain_connection` |
| **contextrouter** | Reasoning — AI gateway, agents, RAG | contextcore | `router_ops` |
| **contextcommerce** | Domain — PIM, commerce agents | contextcore, contextworker, contextrouter | `commerce_ops` |
| **contextworker** | Action — Temporal job runner | contextcore | `worker_ops` |
| **contextshield** | Security — firewall, PII masking | — | — |
| **contextzero** | Privacy — anonymization, personas | — | — |

## Dependency Graph

```
contextcore (kernel)
├── contextbrain
├── contextrouter
├── contextworker
│   └── contextcommerce (also depends on contextcore, contextrouter)
```

## Communication Protocol
- **gRPC** via proto files in `services/contextcore/protos/`
- **ContextUnit** — the universal data envelope
- **ContextToken** — service-to-service authorization

## Agent Skills
Skills are located in `.agent/skills/` and provide specialized capabilities:
- `contextcore` — Core types and proto management
- `brain_ops` — Brain service operations
- `brain_connection` — Brain client connectivity
- `router_ops` — Router service operations
- `commerce_ops` — Commerce/PIM operations
- `worker_ops` — Worker/Temporal operations
- `code_quality` — Shared code quality standards

## Key Rules
1. **Proto files are sacred** — never remove/renumber fields, add as `optional`
2. **Services are agnostic** — zero business logic in this repo
3. **ContextCore exports must be explicit** — module → `__init__.py` → `__all__`
4. **No `os.environ` in core** — use `SharedConfig` (Pydantic BaseSettings)
5. **All gRPC communication** uses ContextUnit protocol

## Projects (External Repos)
- **traverse** — Outdoor equipment e-commerce (ContextCommerce skin)
- **pinkpony** — Solarpunk news agency (ContextRouter workflows)
- **nszu-report-analyst** — Medical analytics (ContextMed)
