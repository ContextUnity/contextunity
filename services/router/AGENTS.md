# ContextRouter

AI gateway, graph compiler, gRPC/REST execution, registration, privacy, and model routing.

Read [router architecture](../../docs/architecture/router-architecture.md), [type boundaries](../../docs/architecture/type-boundaries.md), [tenant registration](../../docs/architecture/project-tenant-registration.md), and the monorepo [AGENTS.md](../../AGENTS.md).

## Commands

Run from `contextunity/`.

| Need | Command |
|---|---|
| Server | `uv run python -m contextunity.router` or `uv run contextrouter serve` |
| Tests | `uv run --package contextunity-router pytest services/router/tests` |
| Lint | `cd services/router && uv run ruff check src tests` |
| Types | `uv run basedpyright services/router/src/contextunity/router --warnings` |

Apply the monorepo writable-UV-cache and direct-heavy-gate rules.

## Invariants

- Use `RouterConfig` / `SharedConfig`; do not read environment variables in logic.
- Use ContextUnit and Core types across boundaries. Coerce L3 input once to named L4 types; use Core narrowing and SDK payload helpers.
- Route model calls through `modules/models/registry` and `ModelInvocationGateway`; provider adapters alone call provider SDKs.
- Keep Brain as retrieval/storage owner; Router orchestrates only.
- Keep platform tools domain-free and manifest-driven. Compile graphs through factories and strict Pydantic config.
- Preserve project identity and tenant scope as separate controls. Intersect tenant scope at ingress.
- Keep Redis registration as SSOT. Import concrete service modules; `service/__init__.py` and `cortex.services` export no facade.
- Use the single declared trace/evidence owner; persist Brain evidence before optional export.
- Follow Core exception, token, and Shield prompt rules.

## Routes

| Trigger | Route |
|---|---|
| Typing, JSON/gRPC, payload boundary | `contextunity-acdd` → contract-boundaries + testing |
| gRPC scopes, interceptors, Shield | `contextunity-acdd` → security |
| Graph/platform tool | `contextunity-acdd` |
| Bug/test failure | `diagnose` |
| Implementation | `tdd` |
| External project | [connect-project-to-router](../../.agents/skills/contextunity-acdd/references/workflows/connect-project-to-router.md) |
