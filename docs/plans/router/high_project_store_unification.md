# ProjectStore Unification — Secrets, Keys & Registry

**Initiative**: `packages/core/discovery`, `services/router`, `packages/core/security`
**Priority**: High
**Status**: ✅ Done

## 1. Context & Goal

### 1.1 Problem Statement

Project registration data (HMAC secrets, API keys, ownership, stream secrets) is
managed by scattered functions in `discovery/projects.py` and `discovery/project_keys.py`.
Each function independently resolves the Redis backend, and each has its own inline
fallback logic when Redis is unavailable. This resulted in:

1. **Lost secrets in local mode** — `register_project()` silently dropped `api_keys`
   and `project_secret` when Redis was not configured (graceful degradation = data loss).
2. **Broken HMAC verification** — the interceptor relied on `get_project_key()` returning
   `None` to trigger its `CU_PROJECT_SECRET` env fallback. When we introduced an
   in-memory cache, it returned a dict *without* `project_secret`, bypassing the fallback.
3. **LLM key injection failure** — `create_llm` Fallback 2 calls `get_project_key(tenant_id)`
   to find `api_keys`. Without Redis, it returned `None` → no API key → `OpenAIError`.
4. **Architecture spaghetti** — secret resolution paths span 4 files with 3+ fallback tiers:
   - `registry/main.py`: Shield → Redis inline → ~~get_env~~ (removed)
   - `interceptors.py`: Redis key_data → env `CU_PROJECT_SECRET` → reject
   - `projects.py`: Redis → silent `return True`
   - `project_keys.py`: Redis → `return None`

### 1.2 What We Changed in This Session (Current State)

#### A. SharedConfig Model (`packages/core/config/models.py`)

Added explicit `*_enabled` flags with `model_post_init` enforcement:

```python
redis_enabled: bool = Field(default=True)
redis_url: str = Field(default="redis://localhost:6379/0")
brain_enabled: bool = Field(default=True)
shield_enabled: bool = Field(default=True)   # enterprise, ON by default
zero_enabled: bool = Field(default=True)      # enterprise, ON by default
local_mode: bool = Field(default=False)
```

`model_post_init` enforces two rules:
1. **`local_mode=True`** → auto-disables `shield_enabled`, `zero_enabled`
2. **`*_enabled=False`** → clears corresponding `*_url` to empty string

Downstream code only checks `if config.shield_url` — no separate enabled checks.

#### B. Discovery Module Extraction (`packages/core/discovery/`)

Split 847-line `discovery.py` monolith into subpackage:

| Module | Responsibility | Lines |
|--------|---------------|-------|
| `_config.py` | Redis URL resolution, key prefixes, TTL constants | ~50 |
| `_client.py` | `SyncRedisClient` wrapper with `RedisNotAvailable` handling | ~60 |
| `_crypto.py` | HMAC-based encrypt/decrypt for Redis at-rest protection | ~105 |
| `projects.py` | `register_project`, `verify_project_owner`, `get_registered_projects` | ~270 |
| `project_keys.py` | `get_project_key`, `update_project_public_key`, `update_project_stream_secret` | ~210 |
| `services.py` | Service heartbeat registration and discovery | ~200 |
| `resolve.py` | `resolve_service_endpoint` (Redis → env → defaults) | ~60 |

#### C. In-Memory Project Cache (Current Hotfix)

Added `_inmemory_projects: dict[str, dict]` to `projects.py`:
- `register_project()` stores all fields (owner, tools, api_keys, project_secret, public_key) in dict when Redis unavailable
- `get_project_key()` reads from `_inmemory_projects` as fallback
- **Problem**: This is a process-level global dict with no lifecycle management, no locking, no cleanup

#### D. Interceptor HMAC Fallback (Current Hotfix)

In `interceptors.py` line 288, added env fallback when `key_data` exists but has no `project_secret`:

```python
secret = key_data.get("project_secret")
if not secret:
    secret = get_core_config().security.project_secret  # ← NEW fallback
```

**Problem**: This duplicates the existing fallback at line 250 (no key_data path).
Two identical fallbacks to the same env var in the same function.

#### E. Registry Secret Resolution (`registry/main.py`)

Cleaned up `create_llm`:
- Removed broken `model_secret_ref` / `get_env()` Fallback 3 (Router process doesn't have project `.env`)
- Removed `model_secret_ref` pop from kwargs
- Fallback 2 (`get_project_key → api_keys`) now works via in-memory cache

#### F. LLM Node Executor (`node_executors/llm.py`)

- Removed `model_secret_ref` from `create_kwargs` (no longer needed)

#### G. Shield Check (`shield_check.py`)

- `_get_shield_url()` now reads from Router config `shield_grpc_host` (not SharedConfig `shield_url`)
- Fail-closed: Shield failure → block request (was: localhost → allow)

#### H. Exception Refactor (`exceptions.py`)

- `ErrorRegistry` added with `all_codes()`, `from_code()`, `register()` methods
- Default error registrations moved to module-level calls
- gRPC handlers extracted to `grpc_errors.py`

#### I. Test Fixes

| Test | Fix |
|------|-----|
| `test_exceptions_contract.py` | `error_registry.all()` → `all_codes()` |
| `test_shield_check.py` | Mock path corrected to `contextunity.router.core.get_core_config` |
| `test_shield_check.py` | Localhost Shield failure test updated for fail-closed behavior |

### 1.3 Rationale for ProjectStore Unification

The current hotfixes work but create architectural debt:
- **`_inmemory_projects`** is a bare dict with no interface contract
- **Fallback chains are implicit** — each consumer has its own Redis-check-then-something pattern
- **Dual paths in interceptor** — same `CU_PROJECT_SECRET` fallback appears in 2 branches
- **No testability** — mocking requires patching globals across modules

A proper `ProjectStore` abstraction would:
1. Eliminate all scattered `if not url: <ad-hoc fallback>` blocks
2. Centralize the "where do project secrets live" decision to a single factory
3. Make testing trivial (inject `InMemoryProjectStore`)
4. Prepare the path for Shield-based secret management (Phase 3)

## 2. Boundaries & Invariants

### Must Not Break
- `register_project()` / `get_project_key()` / `verify_project_owner()` public API signatures
- `__init__.py` exports — all existing imports must continue to work
- HMAC token verification flow in interceptors
- `create_llm` Fallback 2 (api_keys from project store)
- `_crypto.py` encrypt/decrypt — independent of store backend
- `update_project_stream_secret` / `get_project_stream_secret` for BiDi executor
- `register_project` call in `registration.py` line 301 with `api_keys=inline_secrets`

### Files Affected

```
packages/core/src/contextunity/core/discovery/
├── __init__.py           # MODIFY — re-export from store, add get_project_store()
├── _store.py             # NEW    — ProjectStore ABC + InMemoryProjectStore
├── _redis_store.py       # NEW    — RedisProjectStore (extracted from projects.py + project_keys.py)
├── projects.py           # MODIFY — thin proxies calling get_project_store()
├── project_keys.py       # MODIFY — thin proxies calling get_project_store()
├── _config.py            # KEEP   — unchanged
├── _client.py            # KEEP   — unchanged
├── _crypto.py            # KEEP   — unchanged

packages/core/src/contextunity/core/security/
├── interceptors.py       # MODIFY — remove duplicate CU_PROJECT_SECRET fallback

services/router/src/contextunity/router/
├── modules/models/registry/main.py  # REVIEW — confirm Fallback 2 works with new store

packages/core/tests/
├── test_discovery_store.py           # NEW — unit tests for ProjectStore backends
```

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Define ProjectStore Interface

- [x] Create `discovery/_store.py` with:
  ```python
  class ProjectStore(ABC):
      @abstractmethod
      def register(self, project_id, owner_tenant, *, tools, project_secret,
                   public_key_b64, public_key_kid, api_keys) -> bool
      @abstractmethod
      def get_key_material(self, project_id) -> ProjectKeyInfo | None
      @abstractmethod
      def verify_owner(self, project_id, claimed_tenant) -> bool
      @abstractmethod
      def update_stream_secret(self, project_id, stream_secret) -> None
      @abstractmethod
      def get_stream_secret(self, project_id) -> str | None
      @abstractmethod
      def update_public_key(self, project_id, pub_key_b64, pub_kid) -> bool
      @abstractmethod
      def list_projects(self) -> list[dict]
  ```

### Phase 2: Implement InMemoryProjectStore

- [x] In `_store.py`, implement `InMemoryProjectStore`:
  - Thread-safe dict (`threading.Lock`)
  - `project_secret` stored as plain str (in-memory, no at-rest encryption)
  - `api_keys` stored as plain dict
  - `stream_secret` with TTL enforcement
  - No persistence (dies with process — by design)

### Phase 3: Extract RedisProjectStore

- [x] Create `_redis_store.py` with `RedisProjectStore`:
  - Extract Redis CRUD from `projects.py` lines 97-175
  - Extract key material ops from `project_keys.py` lines 22-138
  - Use `_crypto.encrypt/decrypt` for at-rest protection
  - `SyncRedisClient` from `_client.py`
  - Exact same behavior as current Redis paths — zero behavior change

### Phase 4: Factory + Singleton

- [x] In `_store.py`, add factory:
  ```python
  _store_instance: ProjectStore | None = None

  def get_project_store() -> ProjectStore:
      global _store_instance
      if _store_instance is not None:
          return _store_instance
      from ._config import _get_redis_url
      url = _get_redis_url(None)
      if url:
          from ._redis_store import RedisProjectStore
          _store_instance = RedisProjectStore(url)
      else:
          _store_instance = InMemoryProjectStore()
      return _store_instance
  ```
- [x] Add fail-open fallback wrapper so an unusable Redis client does not break local HMAC/API-key lookup paths.
- [x] Add `set_project_store()` / `reset_project_store()` for tests and controlled embedding.

### Phase 5: Convert Public Functions to Proxies

- [x] `projects.py` — `register_project()` becomes:
  ```python
  def register_project(project_id, owner_tenant, **kwargs) -> bool:
      return get_project_store().register(project_id, owner_tenant, **kwargs)
  ```
- [x] `project_keys.py` — `get_project_key()`, `update_project_*` become proxies
- [x] Remove `_inmemory_projects` global dict
- [x] Remove all inline `if not url: <fallback>` blocks

### Phase 6: Clean Interceptor

- [x] In `interceptors.py` `_build_verifier_backend`:
  - Remove duplicate `CU_PROJECT_SECRET` fallback in HMAC branch (lines 288-292)
  - `get_key_material()` now returns `project_secret` from both Redis and InMemory
  - Keep single `CU_PROJECT_SECRET` fallback only in `if not key_data:` branch (lines 246-254)
- [x] Add a focused interceptor test before changing fallback semantics:
  - no project record → `CU_PROJECT_SECRET` dev fallback still works
  - registered project with non-HMAC key data but no `project_secret` does not silently bypass to env secret
  - registered project with stored `project_secret` verifies through `ProjectStore`

### Phase 7: Tests

- [ ] `test_discovery_store.py`:
  - [x] `test_inmemory_register_and_retrieve_key_material`
  - [x] `test_inmemory_owner_conflict_is_rejected`
  - [x] `test_inmemory_stream_secret_ttl`
  - [x] `test_project_store_factory_falls_back_to_inmemory_when_redis_unavailable`
  - [x] `test_public_functions_proxy_to_configured_store`
  - [x] `test_redis_store_encrypt_decrypt` (mock SyncRedisClient)
- [x] Run targeted Core discovery suite: `uv run pytest packages/core/tests/test_discovery_store.py packages/core/tests/test_discovery.py -q`
- [x] Run full Router test suite: `uv run pytest tests/ -x -q` — 749 passed, 9 skipped

### Phase 8: Documentation & Cleanup

- [x] Update `_platform/mid_local_execution_mode.md` section 5 — file already in `done/`, no update needed
- [x] Update `discovery/__init__.py` exports: add `get_project_store`, `ProjectStore`
- [x] MemPalace diary entry
- [x] MemPalace sync: `python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py`
- [x] Extract `_backend_resolver.py` from `interceptors.py` (516→370 lines): verifier resolution + revocation checking

## 4. User Review Required

> [!IMPORTANT]
> This refactor touches the security-critical secret resolution chain.
> The `ProjectStore` ABC introduces a new abstraction layer in `packages/core`.
> All existing public function signatures are preserved as thin proxies.

> [!WARNING]
> **ShieldProjectStore is NOT in scope.** Enterprise Shield secret management
> (Ed25519 keys, session tokens) is a separate concern managed by the interceptor's
> `fetch_project_public_key_async` flow. It can be added as a third backend later.

> [!IMPORTANT]
> The `CU_PROJECT_SECRET` env var fallback in the interceptor remains as a
> **last-resort dev escape hatch** only when no store has the project registered.
> Once a project is registered (via RegisterManifest), the store is the source of truth.
