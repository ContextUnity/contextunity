# Service Tokens

Each ContextUnity service that calls another service creates a **singleton service
token** via a `brain_token.py` module. This ensures centralized, auditable token
management per service.

---

## Architecture

```
┌──────────────┐
│ brain_token.py │ ← One per service (singleton via @lru_cache)
│              │
│ get_brain_   │ → ContextToken(
│ service_     │     token_id="<svc>-brain-service",
│ token()      │     permissions=(...),
│              │   )
└──────────────┘
       │
       ▼
┌──────────────┐
│ BrainClient( │
│   host=...,  │
│   token=↑    │
│ )            │
└──────────────┘
```

---

## Token Registry

| Location | Token ID | Permissions | Purpose |
|---|---|---|---|
| `contextrouter/core/brain_token.py` | `router-brain-service` | `brain:read`, `brain:write`, `memory:read`, `memory:write`, `trace:write` | Router accesses Brain for search, memory, trace logging |
| `contextcommerce/core/brain_token.py` | `commerce-brain-service` | `brain:read`, `brain:write`, `memory:read`, `trace:write` | Commerce syncs products and taxonomy to Brain |
| `contextworker/core/brain_token.py` | `worker-brain-service` | `brain:read`, `brain:write`, `memory:read`, `memory:write`, `trace:write` | Worker runs batch jobs that access Brain |
| `contextview/core/brain_token.py` | `view-brain-service` | `brain:read`, `memory:read`, `trace:read` | View dashboard reads traces and memory (**read-only**) |
| `contextzero/brain_token.py` | `zero-brain-service` | `trace:write` | Zero logs privacy audit trails (**minimal**) |

---

## Pattern

Every `brain_token.py` follows the same structure:

```python
"""Centralized Brain service token for <ServiceName>."""
from __future__ import annotations

from functools import lru_cache
from contextcore import BrainClient, ContextToken


@lru_cache(maxsize=1)
def get_brain_service_token() -> ContextToken:
    """Service-level token for <ServiceName> → Brain communication."""
    return ContextToken(
        token_id="<service>-brain-service",
        permissions=(
            "brain:read",
            "brain:write",
            # ... only what this service needs
        ),
    )
```

### Key Rules

1. **`@lru_cache(maxsize=1)`** — singleton, created once per process
2. **Minimal permissions** — only what the service actually needs
3. **No tenant scoping** — service tokens are admin-level (empty `allowed_tenants`)
4. **Stable `token_id`** — used for logging and auditing

---

## Adding a New Service Token

1. Create `<service>/core/brain_token.py`
2. Define `get_brain_service_token()` with minimal permissions
3. Use it everywhere `BrainClient()` is instantiated:
   ```python
   client = BrainClient(host=..., token=get_brain_service_token())
   ```
4. Run `uv run pytest tests/test_token_compliance.py` — it will verify:
   - The module exists (`TestServiceBrainTokenModules`)
   - All `BrainClient()` calls have `token=` (`TestBrainClientTokenCompliance`)

---

## Non-Brain Service Tokens

For services calling targets other than Brain:

### Router → Zero

```python
# contextrouter/modules/tools/privacy_tools.py
ContextToken(permissions=("zero:*",))
```

### NSZU → Router

```python
# nszu/chat/router_client.py
# Uses create_grpc_metadata_with_token() with project-configured token
```

### ContextWorkshop → Brain

```python
# Uses config.get_system_token() — Workshop has its own config system
```
