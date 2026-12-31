# ContextDjango — Agent Instructions

Typed Django integration for the ContextUnity SDK, ASGI/WSGI lifecycle hooks, and the zero-extra-dependency `FederatedToolkit` MCP JSON-RPC 2.0 + CLI runtime (`contextunity.django.tools`).

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)
**Monorepo agent rules:** [AGENTS.md](../../AGENTS.md)

## Entry & verification

Run from the monorepo root (`contextunity/`).

| Task | Command |
| --- | --- |
| Tests | `UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest packages/django/tests -q --tb=line --strict-markers` |
| Lint | `uv run ruff check packages/django/src packages/django/tests` |
| Types (django — strict) | `uv run basedpyright --project pyrightconfig.json --warnings packages/django` |
| Architecture | `acdd lint --categories all --severity error` |

## Always-On Invariants

1. **Django Isolation (`ARCH-DJANGO-ISOLATION`)**: `packages/django` consumes `contextunity.core` contracts only — never import peer services (`brain`, `router`, `shield`, `worker`, `forge`) or `packages/cli`.
2. **Zero Extra MCP Runtime Dependencies**: `contextunity.django.tools` (`ToolRegistry`, `ToolDispatcher`, `McpJsonRpcServer`, `cli`) uses Python stdlib + Django + `asgiref` + `contextunity-core` only; do not add FastMCP or third-party MCP SDK dependencies.
3. **Authentication Boundary**: `tools/auth.py` accepts `CU_PROJECT_SECRET` (`Bearer`/`Token`, constant-time compare via `contextunity.core.config.env.get_env`) or an active Django staff/superuser session; `settings.SECRET_KEY` MUST be rejected under all configurations. `GET /health` is unauthenticated; `POST <mount_path>` enforces auth by default.
4. **Configuration & Typing**: Read environment variables through `contextunity.core.config.env.get_env` (never bare `os.getenv`/`os.environ.get`), narrow untrusted payloads via `contextunity.core.types` and `contextunity.core.narrowing`, and keep zero `Any`/`cast()`/`# type: ignore`.
5. **Django Test Settings Hygiene**: In pytest suites, use `with override_settings(...):` context managers rather than mixing `@override_settings` decorators with pytest's `settings` fixture so `ROOT_URLCONF` and settings never leak across downstream tests.

## Primary Skill Routing

- **Adding or modifying Django SDK / MCP runtime or tests** → `code-quality` + `test-suite-rules`
- **Debugging or fixing defects** → `close-review-findings`
- **Structural or doc lookup / graph hygiene** → `acdd`
