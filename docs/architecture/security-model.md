# ContextUnity Security Model

This document describes the design, architecture, and configuration of the ContextUnity security model, including per-project isolation, HMAC vs Shield signing, and prompt integrity.

## Per-Project Signing (Always On)
Security is **always enforced** across the ecosystem. There is no toggle to disable authentication or verification.

| Mode | Configuration | Signing | Permissions |
|------|---------------|---------|-------------|
| **Open Source** | `CU_PROJECT_SECRET` | HMAC (stdlib) | Self-declared by project |
| **Enterprise** | `services.shield.enabled` in manifest + `CU_SHIELD_GRPC_URL` | Ed25519 session tokens (Shield signs) | Shield policy controls |

### Generating HMAC Secret (Open Source Mode)
To generate an HMAC secret for a project:
```bash
# Mint an HMAC secret
python -m contextunity.core.cli.mint hmac

# Add to project .env
CU_PROJECT_SECRET=<generated>
CU_ROUTER_GRPC_URL=localhost:50050
```

---

## Token Minting (Where It Lives)

ContextUnity distinguishes **three auth paths**. Do not conflate them.

| Path | Mechanism | Allowed in |
|------|-----------|------------|
| **Bootstrap project auth** | `AuthBackend.get_auth_metadata()` → `TokenBuilder.mint_root()` signed by project HMAC/Shield | SDK clients with `token=None` (extensions, Temporal activities, CLI after bootstrap) |
| **Verified caller token** | HTTP/gRPC metadata → `extract_and_verify_token_*` | Django views, authenticated API handlers |
| **Platform service identity** | `get_brain_service_token(caller)` in `core/tokens.py` (wraps cached `mint_service_token` with least-privilege map) | Router, Worker, Commerce calling Brain only |

### Removed / forbidden in project code

- **`mint_client_token`** — removed from SDK (commit `b466a5aa`). Extensions and
  commerce modules must **not** mint ad-hoc client tokens; use bootstrap auth or a
  verified request token.
- **Direct `mint_service_token` in extensions** — forbidden. CLI dev utilities
  (`packages/cli`) may mint short-lived tokens for local Router introspection only.
- **Direct `mint_service_token` in Forge** — forbidden. Forge forwards operator bearer
  (`CU_FORGE_BOOTSTRAP_BEARER` / credentials from `contextunity local auth login`).

### Outliers (tech debt — migrate to bootstrap or centralized factories)

Legacy View/Workshop call sites were removed with the `services/forge` merge. Remaining direct mint usage is limited to core/Router/Worker paths scheduled for session-token migration.

Router ``shield_client`` now fail-closes without a caller token (no ``mint_service_token`` fallback).
Router ``core/brain_token.get_brain_service_token`` requires non-empty ``allowed_tenants``.

New code must not add more direct mint call sites.

---

## Architecture: Defense in Depth
ContextUnity implements security at multiple independent layers:

```
Layer 6: ROUTER ────── Manifest-Driven Capability Stripping (Token Attenuation per-node)
Layer 5: DATABASE ───── PostgreSQL RLS (app.current_tenant per-query)
Layer 4: STORAGE ────── tenant_connection() context manager (fail-closed)
Layer 3: TOOL ──────── SecureTool.bound_tenant + required_permission
Layer 2: SERVICE ────── ServicePermissionInterceptor (gRPC boundary)
Layer 1: REGISTRATION ─ Three-Layer project ownership (token + granular perm + Redis)
```

- **Manifest-Driven Capability Stripping**: Inside ContextRouter's LangGraph, every node execution is wrapped. Before invoking the LLM, the router automatically attenuates the in-memory token to grant *only* the scopes declared for that specific node in `contextunity.project.yaml` (e.g., `shield:secrets:read:<tenant>/api_keys/SPECIFIC_KEY`), dropping all other privileges. This limits the blast radius of any prompt injection attack.
- **Fail-Closed Principle**: Each layer operates **independently**. Bypassing one does NOT bypass the others.

---

## Token Basics & Canonical Permissions
Service tokens scope identity, authorized tenants, and allowed permissions.

```python
import time
from contextunity.core.tokens import ContextToken
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.identity import get_allowed_tenants, get_project_id

token = ContextToken(
    token_id=f"{get_project_id()}-service",
    permissions=(Permissions.ROUTER_INVOKE, Permissions.DISPATCHER_EXECUTE),
    allowed_tenants=get_allowed_tenants() or (get_project_id(),),
    exp_unix=time.time() + 3600,
)
```

Registration and tenant scope: see `docs/architecture/project-tenant-registration.md`.

### Revocation vs Key Resolution

Redis-backed revocation and signing-key resolution intentionally have different
failure semantics:

- **Revocation checks fail closed.** If a token has a `revocation_id`, Redis must
  be reachable; missing Redis, missing `redis[async]`, timeouts, and transport
  errors all treat the token as revoked. The only exception is explicit
  `local_mode` without Redis, where revocation is skipped for local development.
- **Key resolution allows an HMAC fallback only when no ProjectStore record
  exists.** Registered projects use ProjectStore as the source of truth; if a
  record exists but lacks `project_secret`, verification rejects the token
  instead of falling back to `CU_PROJECT_SECRET`.
- In production, configure Redis and register project key material explicitly so
  revocation and key lookup do not depend on local-only fallback behavior.

### Canonical Permissions Table
| Permission | Who uses it | Grants |
|-----------|-------------|--------|
| `dispatcher:execute` | Project → Router | Call `ExecuteDispatcher` RPC |
| `tools:register:{project_id}` | Project → Router startup | Register tools for THIS project |
| `tool:execute_my_sql` | Project dispatch token | Execute specific tool by name |
| `tool:*` | ⚠️ Avoid in prod | All tools (logs warning) |
| `brain:read` | Any service reading Brain | Read knowledge/traces |
| `stream:executor` | Project stream token | Open ToolExecutorStream |

---

## Prompt Integrity (Tamper-Proofing)
LLM prompts are signed at bootstrap and verified at runtime. Content-addressable versioning provides zero-overhead prompt tracking.

### Flow
1. **SDK Bootstrap** (`_sign_prompt_integrity` in `sdk/bootstrap/manifest.py`): After `prompt_ref` resolution, each prompt text is hashed (SHA-256[:8] → `prompt_version`) and HMAC-signed (→ `prompt_signature`) using `CU_PROJECT_SECRET`.
2. **ArtifactGenerator**: Fields pass through into the Router registration bundle.
3. **SecureNode** (`secure_node.py`): Before LLM invocation, verifies `prompt_signature` against the actual prompt text. Mismatch → `TamperDetectedError` → `grpc.StatusCode.ABORTED`.
4. **Provenance**: `prompt:{llm_name}:{version}` recorded in execution trace.
5. **contextunity.view**: Renders `📝 v:a1b2c3d4` badge in trace step headers.

---

## Key Files & Key Paths
- `contextunity.core/signing.py`: AuthBackend, HmacBackend, SessionTokenBackend, get_signing_backend
- `contextunity.core/tokens.py`: ContextToken, TokenBuilder
- `contextunity.core/permissions/`: has_tool_access, Permissions constants
- `contextunity.core/token_utils/`: serialize_token, parse_token_string, verify_token_string
- `contextunity.core/security/interceptors.py`: ServicePermissionInterceptor (per-project verification)
- `contextunity.core/sdk/bootstrap/`: register_and_start, set_signing_backend, _sign_prompt_integrity
- `contextunity.core/sdk/prompt_integrity.py`: compute_prompt_version, sign_prompt, verify_prompt
- `contextunity.router/cortex/graphs/secure_node.py`: Runtime prompt verification + provenance injection
