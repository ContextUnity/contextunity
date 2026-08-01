# Router modules

Read the Router [service instructions](../../../../AGENTS.md) and
[architecture](../../../../../../docs/architecture/router-architecture.md).
`modules/` holds reusable Router adapters; `cortex/` compiles and executes
graphs, and `service/` handles gRPC ingress.

| Module | Boundary |
|---|---|
| `connectors/` | External source → `AsyncIterator[ContextUnit]` ingestion adapter |
| `models/` | Model resolution, registry, and invocation gateway |
| `observability/` | Run/prompt/tool-effect evidence and optional OTLP export |
| `protocols/` | External protocol schema and mapping |
| `providers/` | Router sink, storage, and rate-limit adapter |
| `retrieval/` | Read-path orchestration, ranking, and citations |
| `tools/` | Manifest-driven platform tool registration and `SecureTool` enforcement |
| `transformers/` | `ContextUnit` enrichment adapter |
| `types/` | Router-local wire type |

## Module rules

- Route model calls through `models/registry` and `ModelInvocationGateway`.
- Register connectors, providers, and tools through their module registries.
- Keep Brain as knowledge storage/retrieval owner; Router composes the read path.
- Keep protocol mappings, provider clients, and graph lifecycle in their
  respective boundaries.
- Add focused registration, admission, and side-effect tests in
  `services/router/tests` for every module change.
