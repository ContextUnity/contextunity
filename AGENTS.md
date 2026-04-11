# ContextUnity — Agent instructions

Guidance for AI agents and contributors working in the ContextUnity monorepo.

## Repo layout

The monorepo uses a three-tier taxonomy based on **how** a component is used:

- **packages/** — Pip-installable libraries imported by services and projects. Foundational, needed by most users.
  - `core` — Kernel: shared types, ContextUnit protocol, gRPC contracts, signing, **centralized exceptions**
  - `cli` — Unified CLI metapackage for local development (planned)
- **extensions/** — Optional domain-specific modules. Not needed by 90% of users; solve narrow vertical problems.
  - `commerce` — Platform: Django Oscar PIM, harvester, product matching
  - `django-grid` — AG Grid integration for Django
- **services/** — Autonomous processes that run as daemons (gRPC servers, Temporal workers). They are started, stopped, and deployed.
  - `brain` — Memory: vector storage, knowledge graph, taxonomy, gRPC service
  - `router` — Gateway: LangGraph agents, LLM routing, RAG, plugin system
  - `worker` — Executor: Temporal workflows, schedules, agent registry
  - `shield` — Security: AI Firewall, policy engine, compliance, audit, signing backends
  - `zero` — Privacy: PII anonymization, persona engine, proxy service
  - `view` — Dashboard: admin UI, MCP server, observability
  - `spatial` — Geo: geospatial intelligence (planned)
  - `workshop` — DevOps: CI/CD pipelines, deployment automation (planned)
- **docs/** — Doc sites (Astro) per component + root-level .md (architecture, deployment). Service-specific reference stays in **services/\<name\>/\<name\>-fulldoc.md** (do not move to root).
- **plans/** — All implementation plans (by theme); single source of truth. No plans live under services/. See plans/readme.md.
- **tests/** — Root-level tests; **tests/integration/** — cross-service integration tests; unit tests stay in **services/\<svc\>/tests/**
- **infrastructure/** — Deploy and run scripts (replaces legacy `deploy/` and `scripts/`)

## Tools and workflows

- **Build/test**: From repo root, `uv sync` then `uv run pytest tests/` or `uv run --package cu.router pytest`
- **Run services**: `./infrastructure/scripts/start_contextunity_services.sh services` (Brain, Router, Worker). Set `PROJECTS_ROOT` if projects live in another repo (e.g. cu-projects).
- **PyPI**: Build and publish per-service via `uv build` in each `services/<name>/`; see `infrastructure/` for deploy/publish scripts.
- **Minting Security Keys**: Use `mise run mint-hmac` (for `CU_PROJECT_SECRET`), `mise run mint-shield` (for `SHIELD_MASTER_KEY`), and `mise run mint-redis` (for `REDIS_SECRET_KEY`). (These wrap `python -m contextunity.core.cli.mint <type>`).

## Agent governance

### Rules (always loaded — `rules/`)
Rules are **mandatory constraints** injected into every agent session via `<MEMORY>`. They define what MUST and MUST NOT be done.

| Rule File | Scope |
|-----------|-------|
| `global-rules.md` | ContextUnit protocol, type safety, git, async-first |
| `service-integration-rules.md` | gRPC patterns, Temporal, Brain storage, embeddings |
| `agent-workflow-rules.md` | Planning mode, sub-agent delegation, verification, regression analysis |
| `agent-quality-rules.md` | Code review standards, tech debt management, lessons loop, SOLID/DRY |
| `no-business-logic-in-packages.md` | Project isolation, no hardcoded tenant/names in packages |
| `context*-rules.md` | Per-service specific constraints |

### Skills (on-demand — `.agent/skills/`)
Skills are **operational procedures** — "how to do X". Agent sees the list, reads SKILL.md when relevant.

| Skill | Purpose |
|-------|---------|
| `planning` | Enter planning mode, write `.agent/todo.md`, manage execution |
| `lessons` | Self-improvement loop, categorized learnings in `.agent/lessons.md` |
| `brain_ops` | Manage Brain: storage, vectors, graph, gRPC |
| `router_ops` | Manage Router: agents, RAG, plugins |
| `worker_ops` | Manage Worker: Temporal workflows, schedules, registry |
| `commerce_ops` | Manage Commerce: PIM, harvester, taxonomy |
| `view_ops` | Manage View: dashboard, MCP server, observability |
| `cu.core` | Kernel: type system, ContextUnit protocol, contracts |
| `brain_connection` | How to connect to Brain via gRPC |
| `service_contracts` | Cross-service API contract verification |
| `new_project` | Scaffold a new ContextUnity project |
| `code_quality` | Run ruff, pytest, formatting checks |

### Agent runtime files (`.agent/`)
| File | Purpose |
|------|---------|
| `.agent/todo.md` | Active task plans with checkboxes (created per-task) |
| `.agent/backlog.md` | Tech debt discovered during work — never fix inline |
| `.agent/lessons.md` | Categorized learnings: `[ARCH]` `[SYNTAX]` `[LOGIC]` `[PROCESS]` `[SECURITY]` `[PERF]` |

### Conventions
- **Per-service AGENTS.md** — In each `services/<name>/AGENTS.md` (if present) for service-specific context, main entry points, and test commands
- Prefer editing code and docs in the appropriate service directory; keep cross-cutting docs in **docs/** and **plans/**.
- Canonical execution and alignment trackers:
  - `plans/readme.md`
  - `plans/documentation_alignment_matrix.md`

## Configuration (STRICT — single entry, no project .env outside config)

- **Single entry per service:** Each service has one place that loads configuration (and, if any, its own `.env`). All code must read settings from that config (e.g. Django `settings`, `get_config()`, `Config.load()`).
- **🚫 FORBIDDEN: direct `os.getenv()` / `os.environ` for managed settings.** All settings defined in `SharedConfig` or `SharedSecurityConfig` MUST be accessed through the config object, NOT through `os.getenv()`. The ONLY exception is the config loading module itself (`config.py`, `settings.py`).
- **Managed settings include:** `CU_SECRET_KEY`, `REDIS_URL`, `LOG_LEVEL`, `CU_PROJECT_SECRET`, `REDIS_SECRET_KEY`, `OTEL_ENABLED`, and all `SharedSecurityConfig` fields. Note: `TENANT_ID` / `CU_TENANT_ID` is NOT a managed env var — tenant identity comes from the manifest (`project.tenant`) via `cu.core.sdk.identity.get_tenant_id()`.
- **Project `.env` only via infrastructure:** Application project `.env` (e.g. `projects/<project_name>/.env`) must **not** be loaded by service code. The only way project env reaches a process is: **infrastructure script** sources `project/.env` and then starts the service; the service then reads already-set `os.environ` through its **own** config module only.
- **Service `.env`:** A service may have its own `.env` under its directory (e.g. `services/view/.env`). Only that service's config (e.g. `config/settings.py`, `cu.worker/config.py`, `Config.load()`) may load it.
- **Adding new env vars:** Always add to `SharedConfig` / `SharedSecurityConfig` first, then reference from service configs. Never scatter raw `os.getenv()` calls.

## Security (STRICT — ContextUnit Protocol)

- **ContextUnit Protocol** (NOT "Biscuit") — our native capability-based access control. `ContextToken` provides permissions, tenant isolation, TTL, and attenuation.
- **SharedSecurityConfig** — unified security config in cu.core. Services MUST NOT define standalone `SecurityConfig` classes. Extend `SharedSecurityConfig` if service-specific fields are needed.
- **SigningBackend** — auto-detected during bootstrap:
  - `SessionTokenBackend` (Enterprise): If `services.shield.enabled` is `true` in `contextunity.project.yaml` and `CU_SHIELD_GRPC_URL` is set, the system makes a gRPC request to Shield to obtain a ready-to-use Session Token and caches this backend.
  - `HmacBackend` (Open Source): If Shield is absent but `CU_PROJECT_SECRET` is set, the classic HMAC backend is created.
- **Permissions:** Open Source = self-declared in token. Enterprise = Shield policy.
- Security always on. No `UnsignedBackend`. No `SIGNING_BACKEND` env var. No `SECURITY_ENFORCEMENT`.
- **Singleton Backend:** `set_signing_backend()` at bootstrap → `get_signing_backend()` everywhere (no args).
- **Token handling:** Always use `cu.core.token_utils` (`serialize_token`, `parse_token_string`, `verify_token_string`). Never write inline HMAC/crypto in services.
- **Redis encryption:** Project secrets stored encrypted at rest via `REDIS_SECRET_KEY`. Set `REDIS_SECRET_KEY=false` for dev.
- **gRPC protos:** Import from `cu.core` (`from contextunity.core import brain_pb2`), never local copies.
- **Architecture conformance tests:** `tests/test_architecture_conformance.py` enforces all of the above. Run before every PR.

## Project-agnostic design

- ContextUnity **does not** import or reference application project code directly. Project-specific paths (harvester config, sync_products, Brain taxonomy) are driven by **env**: `PROJECTS_ROOT`, `HARVESTER_CONFIG_DIR`, `CU_COMMERCE_SYNC_PRODUCTS_PATH`, `CU_BRAIN_PROJECT_PATH`, etc.
- Application projects (e.g. in cu-projects) talk to Brain/Router/Worker via **gRPC** only, using **cu.core** SDK and `CU_BRAIN_GRPC_URL`, `CU_ROUTER_GRPC_URL`, `CU_WORKER_GRPC_URL`.

## Error handling (STRICT — centralized hierarchy)

- **All service exceptions** MUST inherit from `cu.core.exceptions.ContextUnityError`. Never subclass bare `Exception`.
- **gRPC error handlers** (`grpc_error_handler`, `grpc_stream_error_handler`) are in `cu.core.exceptions` — never copy-paste them.
- **Service-specific bases**: `ContextbrainError(ContextUnityError)`, `ContextrouterError(ContextUnityError)` — thin, no logic.
- **Security subclasses**: `ShieldBlockedError → SecurityError`, `PIILeakageError → SecurityError`.
- **ErrorRegistry** maps error codes to exception classes — one global instance in `cu.core.exceptions`.

## Project integration (manifest-driven bootstrap)

- **Manifest**: Every project has `contextunity.project.yaml` — source of truth for graph, nodes, tools, secrets, service enablement.
- **SDK bootstrap**: `bootstrap_django()` or `bootstrap_standalone()` — single call that reads the manifest, compiles the bundle, syncs secrets, sends `RegisterManifest` gRPC to Router, and opens a BiDi stream.
- **Project identity**: Bootstrap caches `project_id` and `tenant_id` from manifest into `cu.core.sdk.identity`. Project code uses `get_project_id()` / `get_tenant_id()` — never env vars like `CU_TENANT_ID`.
- **SDK architecture**: The SDK is **pure transport**. It does NOT execute tools itself. Tool execution is delegated to a registry of functions decorated with `@federated_tool("name")`. This preserves tenant isolation — DSN, credentials, and domain logic never leave the project process.
- **ArtifactGenerator**: Lives in `cu.core.manifest.generators` (Core, not Router). Compiles manifest into flat registration bundles project-side. Resolves `model_secret_ref` from the project's `os.environ`.
- **Federated execution**: Tools marked `execution: federated` in the manifest run project-side. Router sends "execute" via BiDi stream → SDK routes to the project's `@federated_tool` function → result returns via stream. Router never touches the project's database.
- **Secret flow**: `model_secret_ref` in manifest nodes declares env var names. SDK resolves values from `os.environ` and:
  - **Shield ON**: sends API keys to Shield via `PutSecret` (`{tenant}/api_keys/{provider}`). Bundle reaches Router without secrets.
  - **Shield OFF**: includes secrets inline in bundle. Router stores per-tenant in memory. `create_llm(tenant_id=...)` falls back to in-memory store.
- **Scaffold reference**: See `.agent/skills/new_project/SKILL.md` and `packages/core/src/cu.core/manifest/examples/`.

## Communication

- All services use **gRPC** and the **ContextUnit** protocol; protos in `packages/core/protos/`.
- **STRICT ENFORCEMENT**: If you modify ANY `.proto` file, you MUST immediately run `uv run scripts/build_protos.py`. The Git commit hooks and Ansible pre-flight checks will strictly block commits and deployments if they detect untracked generated protobuf changes.
