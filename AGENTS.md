# ContextUnity — Agent instructions

Guidance for AI agents and contributors working in the ContextUnity monorepo.

## Repo layout

- **services/** — Core packages: contextcore, contextbrain, contextrouter, contextworker, contextcommerce, contextview, contextshield, contextspatial, contextworkshop, contextzero
- **docs/** — Doc sites (Astro) per component + root-level .md (architecture, deployment). Service-specific reference stays in **services/\<name\>/\<name\>-fulldoc.md** (do not move to root).
- **plans/** — All implementation plans (by theme); single source of truth. No plans live under services/. See plans/readme.md.
- **tests/** — Root-level tests; **tests/integration/** — cross-service integration tests; unit tests stay in **services/\<svc\>/tests/**
- **infrastructure/** — Deploy and run scripts (replaces legacy `deploy/` and `scripts/`)

## Tools and workflows

- **Build/test**: From repo root, `uv sync` then `uv run pytest tests/` or `uv run --package contextrouter pytest`
- **Run services**: `./infrastructure/scripts/start_contextunity_services.sh services` (Brain, Router, Worker). Set `PROJECTS_ROOT` if projects live in another repo (e.g. cu-projects).
- **PyPI**: Build and publish per-service via `uv build` in each `services/<name>/`; see `infrastructure/` for deploy/publish scripts.

## Skills and conventions

- **.agent/** — Shared skills and workflow descriptions for agents
- **Per-service AGENTS.md** — In each `services/<name>/AGENTS.md` (if present) for service-specific context, main entry points, and test commands
- Prefer editing code and docs in the appropriate service directory; keep cross-cutting docs in **docs/** and **plans/**.
- Canonical execution and alignment trackers:
  - `plans/execution_master_plan.md`
  - `docs/documentation_alignment.md`

## Configuration (STRICT — single entry, no project .env outside config)

- **Single entry per service:** Each service has one place that loads configuration (and, if any, its own `.env`). All code must read settings from that config (e.g. Django `settings`, `get_config()`, `Config.load()`).
- **🚫 FORBIDDEN: direct `os.getenv()` / `os.environ` for managed settings.** All settings defined in `SharedConfig` or `SharedSecurityConfig` MUST be accessed through the config object, NOT through `os.getenv()`. The ONLY exception is the config loading module itself (`config.py`, `settings.py`).
- **Managed settings include:** `CONTEXTUNITY_SECRET_KEY`, `REDIS_URL`, `LOG_LEVEL`, `SIGNING_BACKEND`, `SIGNING_KEY_ID`, `TENANT_ID`, `OTEL_ENABLED`, and all `SharedSecurityConfig` fields.
- **Project `.env` only via infrastructure:** Application project `.env` (e.g. `projects/<project_name>/.env`) must **not** be loaded by service code. The only way project env reaches a process is: **infrastructure script** sources `project/.env` and then starts the service; the service then reads already-set `os.environ` through its **own** config module only.
- **Service `.env`:** A service may have its own `.env` under its directory (e.g. `services/contextview/.env`). Only that service's config (e.g. `config/settings.py`, `contextworker/config.py`, `Config.load()`) may load it.
- **Adding new env vars:** Always add to `SharedConfig` / `SharedSecurityConfig` first, then reference from service configs. Never scatter raw `os.getenv()` calls.

## Security (STRICT — ContextUnit Protocol)

- **ContextUnit Protocol** (NOT "Biscuit") — our native capability-based access control. `ContextToken` provides permissions, tenant isolation, TTL, and attenuation.
- **SharedSecurityConfig** — unified security config in contextcore. Services MUST NOT define standalone `SecurityConfig` classes. Extend `SharedSecurityConfig` if service-specific fields are needed.
- **SigningBackend** — abstract signing interface in `contextcore.signing`. Three implementations:
  - `HmacBackend` — Phase 0 (dev/staging, symmetric shared secret)
  - `Ed25519Backend` — Phase 1 (production, asymmetric: Router signs, others verify)
  - `KmsBackend` — Phase 2 (enterprise, cloud KMS/HSM)
- **Token handling:** Always use `contextcore.token_utils` (`serialize_token`, `parse_token_string`). Never write inline HMAC/crypto in services.
- **gRPC protos:** Import from `contextcore` (`from contextcore import brain_pb2`), never local copies.
- **Architecture conformance tests:** `tests/test_architecture_conformance.py` enforces all of the above. Run before every PR.

## Project-agnostic design

- ContextUnity **does not** import or reference application project code directly. Project-specific paths (harvester config, sync_products, Brain taxonomy) are driven by **env**: `PROJECTS_ROOT`, `HARVESTER_CONFIG_DIR`, `CONTEXTCOMMERCE_SYNC_PRODUCTS_PATH`, `CONTEXTBRAIN_PROJECT_PATH`, etc.
- Application projects (e.g. in cu-projects) talk to Brain/Router/Worker via **gRPC** only, using **contextcore** SDK and `CONTEXT_BRAIN_URL`, `CONTEXT_ROUTER_URL`, `CONTEXT_WORKER_URL`.

## Communication

- All services use **gRPC** and the **ContextUnit** protocol; protos in `services/contextcore/protos/`.
