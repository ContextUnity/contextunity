# ContextRouter

AI gateway, graph compiler, gRPC/REST execution, registration, privacy, and model routing.

Read [router architecture](../../docs/architecture/router-architecture.md), [model extension guide](../../docs/guides/router-model-extension-guide.md), [type boundaries](../../docs/architecture/type-boundaries.md), [tenant registration](../../docs/architecture/project-tenant-registration.md), and the monorepo [AGENTS.md](../../AGENTS.md).

## Commands

Run from `contextunity/`.

| Need | Command |
|---|---|
| Server | `uv run python -m contextunity.router` or `uv run contextrouter serve` |
| Tests | [`TESTS.md`](../../TESTS.md) |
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
| Typing, JSON/gRPC, payload boundary | [type boundaries](../../docs/architecture/type-boundaries.md) + `core-contract-change` + [`TESTS.md`](../../TESTS.md) |
| gRPC scopes, interceptors, Shield | `security-implementation` |
| Graph/platform tool | `contract-planning` + `code-quality` |
| Bug/test failure | `close-review-findings` + `test-suite-rules` |
| Model/provider extension, new model type | [model extension guide](../../docs/guides/router-model-extension-guide.md) |
| External project | [router integration](../../.agents/skills/router-integration/SKILL.md) |
