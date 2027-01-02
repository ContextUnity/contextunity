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
3. **Authentication Boundary**: Route every `POST <mount_path>` of both transports through `check_mcp_post` in `tools/auth.py` and keep its guard order: loopback client (no-auth mode only), `Host`, `Origin`/`Sec-Fetch-Site`, `Content-Type: application/json`, credentials. The built-in verifier accepts only the dedicated `CU_DJANGO_MCP_BEARER` (`Bearer`/`Token`, constant-time compare), or an active staff/superuser session. An explicitly configured `auth_verifier` replaces it and alone decides which credentials to accept, under the same shared guards. For both, a session needs Django CSRF verification, and `settings.SECRET_KEY` is refused as a bearer once, before the verifier runs. Never read `CU_PROJECT_SECRET`. Serve no-auth mode on loopback only. Keep `GET /health` unauthenticated.
4. **Configuration & Typing**: Read environment variables through `contextunity.core.config.env.get_env` (never bare `os.getenv`/`os.environ.get`), narrow untrusted payloads via `contextunity.core.types` and `contextunity.core.narrowing`, and keep zero `Any`/`cast()`/`# type: ignore`.
5. **Django Test Settings Hygiene**: In pytest suites, use `with override_settings(...):` context managers rather than mixing `@override_settings` decorators with pytest's `settings` fixture so `ROOT_URLCONF` and settings never leak across downstream tests.
6. **Dispatch & Outcomes**: Look up tools and validate arguments only in `ToolDispatcher`. Run synchronous tools and callbacks of async paths through thread-sensitive `sync_to_async`. Keep the refusal of `stateful=True` toolkits. Derive transport status only from `ToolOutcome.ok`, and pass callback results through `snapshot_json_object`.
7. **Lifespan & Bounded Input**: Close SDK runtimes only through `close_project_runtimes`, which raises on an unfinished close. Report that failure as `lifespan.shutdown.failed`, and re-raise a server cancellation without a final event. Give every read of HTTP, stdio, and CLI input a size, and count raw bytes before decoding.

## Primary Skill Routing

- **Adding or modifying Django SDK / MCP runtime or tests** → `code-quality` + `test-suite-rules`
- **Debugging or fixing defects** → `close-review-findings`
- **Structural or doc lookup / graph hygiene** → `acdd`
