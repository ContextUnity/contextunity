---
name: security_model
description: ContextUnity security model — per-project signing (HMAC/Shield), token permissions, defense-in-depth, and project compliance. Use when implementing security features or auditing project integrations.
---

# ContextUnity Security Model

## When to Use This Skill

- Adding auth to a new service or project
- Debugging `PermissionError` / `PERMISSION_DENIED` gRPC errors
- Auditing token permissions for correctness
- Understanding per-project signing (HMAC vs Shield)
- Migrating from legacy shared-secret to per-project isolation

---

## Per-Project Signing (Always On)

Security is **always enforced**. There is no toggle.

| Mode | Conf | Signing | Permissions |
|------|------|---------|-------------|
| **Open Source** | `CU_PROJECT_SECRET` | HMAC (stdlib) | Self-declared by project |
| **Enterprise** | `services.shield.enabled` in manifest + `CONTEXTSHIELD_GRPC_URL` | Ed25519 session tokens (Shield signs) | Shield policy controls |

**Removed:** `SIGNING_BACKEND`, `SECURITY_ENABLED`, `SECURITY_ENFORCEMENT`, `UnsignedBackend`, `EnforcementMode`.

```bash
# Generate HMAC secret for a project
python -m contextcore.cli.mint hmac

# Add to project .env
CU_PROJECT_SECRET=<generated>
CONTEXTROUTER_GRPC_URL=localhost:50050
```

---

## Architecture: Defense in Depth

```
Layer 6: ROUTER ────── Manifest-Driven Capability Stripping (Token Attenuation per-node)
Layer 5: DATABASE ───── PostgreSQL RLS (app.current_tenant per-query)
Layer 4: STORAGE ────── tenant_connection() context manager (fail-closed)
Layer 3: TOOL ──────── SecureTool.bound_tenant + required_permission
Layer 2: SERVICE ────── ServicePermissionInterceptor (gRPC boundary)
Layer 1: REGISTRATION ─ Three-Layer project ownership (token + granular perm + Redis)
```

**Manifest-Driven Capability Stripping:** Inside ContextRouter's LangGraph, every node execution is wrapped. Before invoking the LLM, the router automatically attenuates the in-memory token to grant *only* the scopes declared for that specific node in `contextunity.project.yaml` (e.g., `shield:secrets:read:<tenant>/api_keys/SPECIFIC_KEY`), dropping all other privileges. This limits the blast radius of any prompt injection attack.

Each layer operates **independently**. Bypassing one does NOT bypass the others.

---

## Token Basics

```python
import time
from contextcore.tokens import ContextToken
from contextcore.permissions import Permissions
from contextcore.sdk.identity import get_tenant_id, get_project_id

# Service token (machine-to-machine)
token = ContextToken(
    token_id="my-service",
    permissions=("dispatcher:execute", "tool:execute_my_sql", "brain:read"),
    allowed_tenants=("my_tenant",),  # Empty = admin (all tenants)
)

# Use get_tenant_id() / get_project_id() from manifest (not env)
token = ContextToken(
    token_id=f"{get_project_id()}-service",
    permissions=(Permissions.ROUTER_INVOKE, Permissions.DISPATCHER_EXECUTE),
    allowed_tenants=(get_tenant_id() or "my-project",),
    exp_unix=time.time() + 3600,
)
```

### Canonical Permissions

| Permission | Who uses it | Grants |
|-----------|-------------|--------|
| `dispatcher:execute` | Project → Router | Call `ExecuteDispatcher` RPC |
| `tools:register:{project_id}` | Project → Router startup | Register tools for THIS project |
| `tool:execute_my_sql` | Project dispatch token | Execute specific tool by name |
| `tool:*` | ⚠️ Avoid in prod | All tools (logs warning) |
| `brain:read` | Any service reading Brain | Read knowledge/traces |
| `stream:executor` | Project stream token | Open ToolExecutorStream |

---

## Project Integration: Security Checklist

### ✅ Manifest-Driven Bootstrap

```python
# Identity comes from manifest, NOT env
from contextcore.sdk.identity import get_tenant_id, get_project_id

config = ProjectBootstrapConfig.from_env(manifest_path="contextunity.project.yaml")
register_and_start(config=config, tool_handler=my_handler)
# project_id, tenant_id cached from manifest
```

### ✅ Dispatch Token

```python
import time
from contextcore.tokens import ContextToken
from contextcore.permissions import Permissions
from contextcore.sdk.identity import get_tenant_id, get_project_id

token = ContextToken(
    token_id=f"{get_project_id()}-service",
    permissions=(
        Permissions.ROUTER_INVOKE,
        Permissions.DISPATCHER_EXECUTE,
        f"tool:execute_{tool_name}",  # Specific, not tool:*
        Permissions.BRAIN_READ,
    ),
    allowed_tenants=(get_tenant_id() or "my-project",),
    exp_unix=time.time() + 3600,
)
```

### ✅ Channel Creation

```python
from contextcore.grpc_utils import create_channel_sync
channel = create_channel_sync(router_url)  # TLS-aware via GRPC_TLS_ENABLED
```

---

## Prompt Integrity (Tamper-Proofing)

LLM prompts are signed at bootstrap and verified at runtime. Content-addressable versioning provides zero-overhead prompt tracking.

### Flow

1. **SDK Bootstrap** (`_sign_prompt_integrity` in `sdk/bootstrap/manifest.py`): After `prompt_ref` resolution, each prompt text is hashed (SHA-256[:8] → `prompt_version`) and HMAC-signed (→ `prompt_signature`) using `CU_PROJECT_SECRET`.
2. **ArtifactGenerator**: Fields pass through into the Router registration bundle.
3. **SecureNode** (`secure_node.py`): Before LLM invocation, verifies `prompt_signature` against the actual prompt text. Mismatch → `TamperDetectedError` → `grpc.StatusCode.ABORTED`.
4. **Provenance**: `prompt:{node_name}:{version}` recorded in execution trace.
5. **ContextView**: Renders `📝 v:a1b2c3d4` badge in trace step headers.

### When signing is skipped

- Node has no `prompt_ref` (tool nodes, routing nodes) — nothing to sign

---

## Key Files

| File | Purpose |
|------|---------|
| `contextcore/signing.py` | AuthBackend, HmacBackend, SessionTokenBackend, get_signing_backend |
| `contextcore/tokens.py` | ContextToken, TokenBuilder |
| `contextcore/permissions/` | has_tool_access, Permissions constants |
| `contextcore/token_utils.py` | serialize_token, parse_token_string, verify_token_string |
| `contextcore/security/interceptors.py` | ServicePermissionInterceptor (per-project verification) |
| `contextcore/sdk/bootstrap/` | register_and_start, set_signing_backend, _sign_prompt_integrity |
| `contextcore/sdk/prompt_integrity.py` | compute_prompt_version, sign_prompt, verify_prompt |
| `contextrouter/cortex/graphs/secure_node.py` | Runtime prompt verification + provenance injection |

---

## References

- `plans/security_asymmetric_isolation.plan.md` — implementation plan
- `docs/website/src/content/docs/core/security.md` — Security Integration (website source)
- `AGENTS.md` — Security section
