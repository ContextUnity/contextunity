# TUI Observability Interface
**Initiative**: Platform CLI / Local Dev Experience
**Priority**: High
**Status**: 🔨 In Progress

## 1. Context & Goal

The TUI (`--tui` flag on `contextunity local up`) provides a Textual-based terminal multiplexer for observing the entire local platform in a single terminal. It replaces the need for tmux/multiple terminals when developing against ContextUnity services.

**Rationale**: Local development involves 4+ services (Router, Brain, Worker, View) plus project subprocesses. Without a unified observability interface, developers must juggle terminals, miss critical logs, and lack visibility into the registered project state. The TUI solves this by providing per-service log tabs, live project manifest inspection, and configuration display — all in one screen.

## 2. Boundaries & Invariants

### Files
- `packages/cli/src/contextunity/cli/tui.py` — Main TUI app (SupervisorTUI)
- `packages/cli/src/contextunity/cli/local_supervisor.py` — LocalSupervisor (non-TUI mode)
- `services/router/src/contextunity/router/service/mixins/registration.py` — RegisterManifest handler
- `services/router/src/contextunity/router/service/mixins/persistence.py` — Redis bundle persistence
- `packages/core/protos/router.proto` — Router gRPC service definition (Phase 3)

### Invariants
- TUI must NEVER import router/brain/worker internals directly — all data via Redis or gRPC
- Configuration display must REDACT all secrets (pattern-based: `secret`, `key`, `password`, `token`, `credential`, `hmac`)
- Pydantic model_fields accessed at class level (not instance) to avoid V3 deprecation
- All errors inherit from `ContextUnityError`
- No `os.environ` in config display — only Pydantic model values
- Subprocess lifecycle: SIGTERM → 5s grace → SIGKILL with named logging

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Core TUI Infrastructure ✅

- [x] **Textual app scaffolding** — `SupervisorTUI` with `TabbedContent`, `Header`, `Footer`
- [x] **Per-service log tabs** — Main, Router, Brain, Worker, View with `RichLog` widgets
- [x] **Subprocess management** — `start_new_session=True`, pipe-based stdout capture, threaded readers
- [x] **Graceful shutdown** — SIGTERM → 5s wait → SIGKILL with process name logging
- [x] **Mnemonic hotkeys** — `m/r/b/w/v/p/c` for tab switching, `q` quit, `R` restart
- [x] **Log suppression** — Filter Django dev server noise (startup warnings)

### Phase 2: Service Logging Fixes ✅

- [x] **Router subprocess logging** — Added `setup_logging()` to `router/service/local.py` entry point
- [x] **Brain subprocess logging** — Added `setup_logging()` to `brain/service/local.py` entry point
- [x] **Worker subprocess logging** — Added `setup_logging()` to `worker/local.py` entry point
- [x] **PYTHONUNBUFFERED=1** — Forced on all subprocesses for real-time log streaming

### Phase 3: Config Tab ✅

- [x] **Service configuration display** — `ServiceConfig` fields rendered via `load_service_config()`
- [x] **Security configuration display** — `SharedSecurityConfig` fields rendered separately
- [x] **Secret redaction** — Pattern-based `_redact()` for sensitive fields
- [x] **Pydantic V3 compliance** — `model_fields` accessed on class, not instance
- [x] **Word wrap** — `RichLog(wrap=True)` to prevent horizontal overflow

### Phase 4: Projects Tab — Redis Discovery ✅

- [x] **Auto-refreshing poll** — Background thread polls every 10s (0.5s granularity for stop signal)
- [x] **Project cards as columns** — `ProjectCard` widgets in `Horizontal` container with scroll
- [x] **Registry data** — owner, security mode (shield/hmac/none), key ID
- [x] **Bundle data from Redis** — `router:registrations:<project_id>` persisted bundles
- [x] **Rich manifest rendering**:
  - Tools with types (bidi, sql, commerce, etc.)
  - Graphs with source type (template/builtin/inline), default marker ★
  - Nodes: name, type, LLM model, PII 🔒 indicator, tool bindings
  - Edges: simplified flow (source → target, conditional branches)
  - Policy: default LLM, fallback models, langfuse on/off
  - Services enabled list

### Phase 5: IntrospectRegistrations RPC — HMAC (Minimal) 📋

Router exposes registered manifest data via gRPC for environments without Redis.

- [x] **Proto addition** — Add `IntrospectRegistrations` to `RouterService` in `router.proto`
- [x] **Rebuild stubs** — `uv run scripts/build_protos.py`
- [x] **Router handler** — New mixin method reading from `_project_configs`, `_project_tools`, `_project_graphs`
- [x] **Response sanitization** — Strip `project_secret`, `api_keys`, `stream_secret`, `model_secret_ref`, `prompt_ref`
- [x] **Interceptor permission** — `"IntrospectRegistrations": "router:introspect"` in permission map
- [x] **HMAC auth in local mode** — Interceptor accepts HMAC token when `CU_LOCAL_MODE=1`, even if Shield is configured
- [x] **TUI gRPC client** — Fallback path: if Redis bundles empty, call `IntrospectRegistrations` with HMAC-signed token
- [x] **Token minting in TUI** — `HmacBackend().create_token(permissions=["router:introspect"], allowed_tenants=["*"], ttl=60)`

**Fallback chain:**
```
1. Redis bundles (router:registrations:*)     → fast, no auth
2. gRPC IntrospectRegistrations (HMAC token)  → no-Redis fallback
3. Empty card: "Waiting for projects..."      → last resort
```

**Interceptor logic:**
```python
# In CU_LOCAL_MODE, accept HMAC for introspection even when Shield is primary
if rpc_name == "IntrospectRegistrations" and os.environ.get("CU_LOCAL_MODE") == "1":
    try:
        return HmacBackend().verify(token)
    except Exception:
        pass  # fall through to Shield
```

### Phase 6: IntrospectRegistrations — Shield Broker (Future) 📋

Full production-grade flow using Shield as identity broker.

- [ ] **Shield `IssueServiceToken` RPC** — Shield issues scoped session tokens to platform CLI tools
- [ ] **CLI Shield client** — `cu` CLI requests session token from Shield with `router:introspect` scope
- [ ] **Ed25519 verification** — Router verifies Shield-issued token via standard Shield flow
- [ ] **Multi-tenant scoping** — Admin token sees all projects; project token sees only own manifest
- [ ] **Token caching** — CLI caches Shield session token for TTL duration (avoid per-call round-trip)

**Flow:**
```
CLI → Shield.IssueServiceToken(scope="router:introspect")
   ← session_token (Ed25519, TTL=60s)
CLI → Router.IntrospectRegistrations(session_token)
      Router → Shield.Verify(session_token) ✓
   ← sanitized manifest data
```

### Phase 7: UX Polish (Future) 📋

- [ ] **Log search/filter** — `/` key to activate search within active RichLog
- [ ] **Config hot-reload** — Watch `settings.yaml` for changes, re-render Config tab
- [ ] **Interactive project actions** — Trigger re-indexing, graph reload from Projects tab
- [ ] **Service health indicators** — Green/red dots next to tab names
- [ ] **`contextunity stop`** — CLI command to stop a running TUI/supervisor (currently Ctrl+C only)

## 4. Authentication Design

### Local Mode (CU_LOCAL_MODE=1)

| Component | Auth Mechanism | Secret |
|-----------|---------------|--------|
| CLI → Router | HMAC | `CU_PROJECT_SECRET` (shared via env) |
| Project → Router | HMAC | `CU_PROJECT_SECRET` (shared via env) |
| CLI → Shield | N/A (Shield is local) | — |

HMAC is always available because `CU_PROJECT_SECRET` is set by the CLI before launching services. Both the TUI and the Router have it.

### Production Mode

| Component | Auth Mechanism | Secret |
|-----------|---------------|--------|
| CLI → Shield | Ed25519 service identity | Platform keypair |
| CLI → Router | Shield session token | Ed25519 (via Shield) |
| Project → Router | Shield session token | Project keypair |

Shield acts as the central identity broker. CLI must authenticate with Shield first.

## 5. User Review Required

> [!IMPORTANT]
> Phase 5 (IntrospectRegistrations HMAC) requires modifying `router.proto` and rebuilding gRPC stubs. This is a new RPC surface on the Router.

> [!IMPORTANT]
> The HMAC fallback in the interceptor (`CU_LOCAL_MODE` check) creates a deliberate auth bypass for local development. This is safe because: (1) only in local mode, (2) Router listens on localhost, (3) read-only RPC, (4) HMAC still requires shared secret.
