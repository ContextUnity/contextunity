# contextunity architecture

updated: 2026-02-13
status: active

## core model

ContextUnity is a multi-service platform where shared runtime services are:

- `contextbrain` (memory/knowledge, gRPC)
- `contextrouter` (orchestration/dispatcher, gRPC)
- `contextworker` (execution/workflows, gRPC)

All inter-service contracts use `ContextUnit` with capability checks via `ContextToken`.

## boundaries and principles

- shared services are started once and reused by multiple projects
- tenant isolation is enforced by tenant-aware data access
- security checks must happen at service boundaries (router/brain/worker)
- project repositories integrate via gRPC SDK endpoints (`CONTEXT_*_URL`)

## current architecture priority

1. enforce token validation consistently at runtime boundaries
2. keep sub-agent execution path fully operational
3. align docs/plans with implemented behavior

## repositories (overview)

| Repository      | Type    | Role                          | License      |
|----------------|---------|--------------------------------|--------------|
| contextcore    | Lib     | Kernel, Protos, Telemetry     | MIT          |
| contextrouter  | Service | AI Gateway, A2A, Payments       | Apache 2.0   |
| contextworker  | Service | Compute, Temporal Workflows   | MIT          |
| contextcommerce| Platform| Django, Agents, Oscar/Wagtail | MIT          |
| contextbrain   | Service | RAG, SmartMemory               | Open Core    |
| contextshield  | Service | Security (Rust), Audit         | Source Avail.|
| contextspatial  | Service | Audio, VR, AR Engine          | MIT          |
| contextzero    | Service | Privacy, Voice Morphing       | MIT          |
| contextworkshop| App     | IDE, Debugger                  | Proprietary  |
| contextview    | Lib     | Nuxt SDK, AG-UI                | MIT          |

Source: `docs/unity/repositories.md`. Vision, ecosystem narrative, and audit: `docs/unity/ecosystem.md`, `docs/unity/audit_report.md`.

## references

- execution plan: `plans/execution_master_plan.md`
- roadmap: `docs/roadmap.md`
- deployment: `docs/deployment.md`
- projects config: `docs/projects.md`
- landing and ecosystem docs: `docs/unity/`
