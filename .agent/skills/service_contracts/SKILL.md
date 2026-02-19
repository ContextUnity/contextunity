---
name: service_contracts
description: How to verify ContextUnity service API contracts, proto definitions, and cross-service compliance.
---

# Service Contracts Verification

This skill explains the ContextUnity service architecture and how to verify that
all API contracts, proto definitions, and cross-service integrations are consistent.

## Architecture Overview

ContextUnity is a monorepo with 8 services, all communicating via **ContextUnit** — the universal data envelope:

```
contextcore      — Kernel: types, tokens, protos, signing, discovery
contextbrain     — Knowledge Storage: vector search, graph, news engine
contextrouter    — Agent Orchestration: LangGraph, tools, dispatcher
contextcommerce  — PIM: harvester, gardener, product matching
contextworker    — Temporal-based background task runner
contextshield    — AI Firewall: policy engine, compliance, audit
contextzero      — Privacy Proxy: PII masking, personas, ephemeral encryption
contextview      — Admin Dashboard (Django/Wagtail)
```

## The ContextUnit Protocol

**Every** gRPC call uses `ContextUnit` (defined in `context_unit.proto`) as both request and response.
However, **DO NOT** construct protobuf messages directly.
Always use the Pydantic `ContextUnit` model from `contextcore.sdk`.

### The Golden Rule
1. Instantiate: `unit = ContextUnit(payload={...}, provenance=["..."])`
2. Serialize: `req = unit.to_protobuf(context_unit_pb2)`
3. Deserialize: `unit = ContextUnit.from_protobuf(resp)`

**Forbidden Pattern:**
`unit = context_unit_pb2.ContextUnit()` -> ❌ STRICTLY FORBIDDEN.

Domain data goes in `payload` (a `google.protobuf.Struct`).

### Proto ↔ Pydantic Mapping

| Proto field      | Pydantic field    | Type                |
|-----------------|-------------------|---------------------|
| `unit_id`       | `unit_id`         | UUID / string       |
| `trace_id`      | `trace_id`        | UUID / string       |
| `payload`       | `payload`         | Struct / dict       |
| `provenance`    | `provenance`      | repeated string     |
| `chain_of_thought` | `chain_of_thought` | CotStep[]      |
| `metrics`       | `metrics`         | UnitMetrics         |
| `security`      | `security`        | SecurityScopes      |
| `created_at`    | `created_at`      | Timestamp/datetime  |

## Service Protos

| Proto file       | Service           | Package           | RPCs |
|-----------------|-------------------|-------------------|------|
| `brain.proto`   | BrainService      | `contextbrain`    | 12   |
| `router.proto`  | RouterService     | `contextrouter`   | 4    |
| `commerce.proto`| CommerceService   | `contextcommerce` | 7    |
| `worker.proto`  | WorkerService     | `contextworker`   | 3    |
| `shield.proto`  | ShieldService     | `contextshield`   | 8    |
| `zero.proto`    | ZeroService       | `contextzero`     | 6    |
| `admin.proto`   | AdminService      | `contextunity`    | 14   |

## Key API Contracts to Verify

### 1. Shield Firewall API

The **actual** Shield API is:
```python
from contextshield import Shield
shield = Shield()
result = shield.check(user_input="...", context="...")  # ← .check() NOT .scan()
result.allowed    # bool
result.blocked    # bool
result.flags      # list of Flag objects
result.severity   # Severity enum
result.latency_ms # float
```

⚠️ **Common Mistake**: Using `shield.scan()` instead of `shield.check()`.
The Router tools map this correctly: `shield_scan` tool → calls `shield.check()`.

### 2. SecurityGuard API

`contextcore.security.SecurityGuard` wraps Shield:
```python
guard = get_security_guard()
result = guard.check_input(user_input="...", context_text="...")
result.allowed   # bool
result.reason    # str
result.blocked   # property (not result.allowed)
```

### 3. ContextToken API

```python
from contextcore.tokens import ContextToken, TokenBuilder

token.has_permission("catalog:read")    # exact match
token.can_access_tenant("acme")         # True if empty allowed_tenants (admin)
token.can_read(security_scopes)         # against SecurityScopes
token.can_write(security_scopes)        # against SecurityScopes
token.is_expired()                      # checks exp_unix

builder = TokenBuilder()
builder.mint_root(user_ctx={}, permissions=[...], ttl_s=3600, allowed_tenants=[...])
builder.attenuate(token, permissions=[...])
builder.verify(token, required_permission="...")
builder.verify_unit_access(token, unit, operation="read"|"write")
```

### 4. Token Serialization Flow

```
ContextToken → serialize_token(token) → "kid.payload_b64.signature" → parse_token_string(str) → ContextToken
```

Backends: `UnsignedBackend` (dev), `Ed25519Backend` / `KmsBackend` (prod, from contextshield).

### 5. Proto Exports

Generated stubs live in two locations:
- `contextcore/` — older stubs (brain, commerce, router, worker, context_unit)
- `contextcore/generated/` — newer stubs including shield and zero

**Both must be importable.** The `compile_protos.sh` script generates to `generated/`
and also copies to root for backward compatibility.

### 6. SecureTool Contract

Every tool in Router is wrapped in `SecureTool` (enforced at registration):

```python
from contextrouter.modules.tools import SecureTool

# SecureTool enforces:
# - required_permission: token must have `tool:{name}` (auto-generated)
# - bound_tenant: tool only executes for its owning tenant
# - skip_auth: False by default — only mark_infra() can bypass
# - _enforce_permission() runs on EVERY _run()/_arun() call

# Key behaviors:
# - admin:all in token → bypasses tenant isolation (god-mode)
# - ImportError on contextcore.permissions → PermissionError (fail-closed)
# - No token → PermissionError (fail-closed)
```

⚠️ **Common Mistake**: Registering tools without `bound_tenant`. All tools registered via `RegisterTools` automatically get `bound_tenant=project_id`.

### 7. Registration Security Contract (Three-Layer)

When security is enabled, `RegisterTools` enforces:
- **Layer A**: `token.allowed_tenants` must include `project_id`
- **Layer B**: `has_registration_access(perms, project_id)` — project-specific or generic
- **Layer C**: Redis project registry — server-side ownership verification

Permission hierarchy:
- `tools:register:acme` — project-specific (preferred)
- `tools:register` — generic (admin use only)
- `admin:all` — superadmin bypass

`DeregisterTools` also enforces Layers A+B and cleans up stream secrets.

### 8. __init__.py Exports

Every module MUST export all public API in `__all__`.
Every public import MUST be listed in the parent `__init__.py`.
This is enforced by the contextcore-rules.md user rule.

### 9. Exception Hierarchy Contract

All service exceptions MUST inherit from `contextcore.exceptions.ContextUnityError`:

```python
from contextcore.exceptions import ContextUnityError

# ✅ Service-specific base:
class ContextbrainError(ContextUnityError): pass

# ✅ gRPC handlers from contextcore:
from contextcore.exceptions import grpc_error_handler

# ❌ NEVER: bare Exception, copy-paste of ErrorRegistry or gRPC handlers
```

Exception codes map to gRPC status codes via `get_grpc_status_code()` in `contextcore.exceptions`.

| Error Code | gRPC Status |
|------------|-------------|
| `SECURITY_ERROR` | `PERMISSION_DENIED` |
| `CONFIGURATION_ERROR` | `FAILED_PRECONDITION` |
| `RETRIEVAL_ERROR` | `NOT_FOUND` |
| `STORAGE_ERROR` / `DB_CONNECTION_ERROR` | `UNAVAILABLE` |
| `MODEL_ERROR` | `INTERNAL` |
| `INGESTION_ERROR` / `TRANSFORMER_ERROR` | `INVALID_ARGUMENT` |

## How to Run Contract Tests

```bash
# From workspace root:
uv run --project services/contextrouter pytest services/contextrouter/tests/unit/test_service_contracts.py -v

# Exception contract tests:
uv run --project services/contextbrain pytest services/contextbrain/tests/unit/test_exceptions_contract.py -v
uv run --project services/contextrouter pytest services/contextrouter/tests/unit/test_exceptions_contract.py -v

# Individual service tests:
uv run --project services/contextzero pytest services/contextzero/tests/ -v
uv run --project services/contextshield pytest services/contextshield/tests/ -v
uv run --project services/contextcore pytest services/contextcore/tests/ -v
```

## Common Contract Errors

1. **API mismatch**: Using `Shield.scan()` instead of `Shield.check()`
2. **Missing proto exports**: New protos not added to `contextcore/__init__.py`
3. **Payload field naming**: Proto Struct preserves snake_case, not camelCase
4. **Token tenant check**: Empty `allowed_tenants` means admin (all tenants), NOT blocked
5. **SecurityScopes empty**: Empty read/write scope means unrestricted, NOT denied
6. **ContextUnit.from_protobuf** vs direct pb2 access: Always use SDK models when possible
7. **Bare Exception subclass**: Service errors MUST inherit `ContextUnityError`, not `Exception`
8. **Copy-pasted gRPC handlers**: Import `grpc_error_handler` from `contextcore.exceptions`

