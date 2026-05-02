---
name: enforce-security-model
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
| **Enterprise** | `services.shield.enabled` in manifest + `CU_SHIELD_GRPC_URL` | Ed25519 session tokens (Shield signs) | Shield policy controls |

**Removed:** `SIGNING_BACKEND`, `SECURITY_ENABLED`, `SECURITY_ENFORCEMENT`, `UnsignedBackend`, `EnforcementMode`.

```bash
# Generate HMAC secret for a project
python -m contextunity.core.cli.mint hmac

# Add to project .env
CU_PROJECT_SECRET=<generated>
CU_ROUTER_GRPC_URL=localhost:50050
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
from contextunity.core.tokens import ContextToken
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.identity import get_tenant_id, get_project_id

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
from contextunity.core.sdk.identity import get_tenant_id, get_project_id

config = ProjectBootstrapConfig.from_env(manifest_path="contextunity.project.yaml")
register_and_start(config=config, tool_handler=my_handler)
# project_id, tenant_id cached from manifest
```

### ✅ Dispatch Token

```python
import time
from contextunity.core.tokens import ContextToken
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.identity import get_tenant_id, get_project_id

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
from contextunity.core.grpc_utils import create_channel_sync
channel = create_channel_sync(router_url)  # TLS-aware via GRPC_TLS_ENABLED
```

---


## Prompt Integrity (Tamper-Proofing)

LLM prompts are signed at bootstrap and verified at runtime. Content-addressable versioning provides zero-overhead prompt tracking.

### Flow

1. **SDK Bootstrap** (`_sign_prompt_integrity` in `sdk/bootstrap/manifest.py`): After `prompt_ref` resolution, each prompt text is hashed (SHA-256[:8] → `prompt_version`) and HMAC-signed (→ `prompt_signature`) using `CU_PROJECT_SECRET`.
2. **ArtifactGenerator**: Fields pass through into the Router registration bundle.
3. **SecureNode** (`secure_node.py`): Before LLM invocation, verifies `prompt_signature` against the actual prompt text. Mismatch → `TamperDetectedError` → `grpc.StatusCode.ABORTED`.
4. **Provenance**: `prompt:{llm_name}:{version}` recorded in execution trace.
5. **contextunity.view**: Renders `📝 v:a1b2c3d4` badge in trace step headers.

### When signing is skipped

- Node has no `prompt_ref` (tool nodes, routing nodes) — nothing to sign

---


## Key Files

| File | Purpose |
|------|---------|
| `contextunity.core/signing.py` | AuthBackend, HmacBackend, SessionTokenBackend, get_signing_backend |
| `contextunity.core/tokens.py` | ContextToken, TokenBuilder |
| `contextunity.core/permissions/` | has_tool_access, Permissions constants |
| `contextunity.core/token_utils.py` | serialize_token, parse_token_string, verify_token_string |
| `contextunity.core/security/interceptors.py` | ServicePermissionInterceptor (per-project verification) |
| `contextunity.core/sdk/bootstrap/` | register_and_start, set_signing_backend, _sign_prompt_integrity |
| `contextunity.core/sdk/prompt_integrity.py` | compute_prompt_version, sign_prompt, verify_prompt |
| `contextunity.router/cortex/graphs/secure_node.py` | Runtime prompt verification + provenance injection |

---


## References

- `plans/security_asymmetric_isolation.plan.md` — implementation plan
- `docs/website/src/content/docs/core/security.md` — Security Integration (website source)
- `AGENTS.md` — Security section

---


# contextunity.shield Policy Management (Advanced)

## When to Use This Section

- You changed `contextunity.project.yaml` but the new permissions or tools are returning `PERMISSION_DENIED` or `Attenuation violation`.
- You need to register a new project's capabilities in the ContextUnity ecosystem.
- You are debugging token mismatches between what the project requests and what the Router allows.

## ⚠️ Core Concept: Zero-Trust Policy Sync

**Changing the `contextunity.project.yaml` manifest does NOT automatically update the project's permissions in the running system.**

By design in our Zero-Trust architecture, a project application (e.g., the Django backend) **cannot** unilaterally elevate its own privileges by altering its manifest and sending it to Shield. The policies enforced by `contextunity.shield` live inside `shield.db` and dictate what Session Tokens are issued to the project.

The policy must be **explicitly synchronized** by a top-level administrative process (like Ansible, a CI pipeline, or an administrator) using the `SHIELD_MASTER_KEY`.

## How to Synchronize a Project Policy

If you modified the permissions or `tools` in a project's `contextunity.project.yaml`, you must push these changes to Shield's database.

```bash
# 1. Point to the contextunity.shield gRPC service
export CU_SHIELD_GRPC_URL=localhost:50054

# 2. Provide the infrastructure master key (allows admin token minting)
export SHIELD_MASTER_KEY=your_base64_master_key_here

# 3. Run the synchronization command using contextunity.core admin CLI
uv run --package contextunity.core python -m contextunity.core.cli.admin sync-policy /path/to/project/contextunity.project.yaml
```

**Expected output:**
```
🔄 Syncing policy for 'contextmed' via gRPC to localhost:50054...
✅ Policy updated for 'contextmed'
```

### Applying the New Policy

After successfully syncing the policy, the running application might still be using a cached Session Token with the old permissions. 
**You must restart the project's application server (e.g., Django / FastAPI)** so that it abandons its cached session token and requests a fresh one from Shield.

## Troubleshooting Policies

### "Attenuation violation: requested permissions exceed parent scope"
**Symptom:** The `contextunity.router` graph execution fails with an error that `['tool:my_new_tool']` exceeds the parent scope.
**Cause:** 
1. The tool `my_new_tool` was not present in the project's policy in `shield.db` when the Session Token was minted.
2. The `contextunity.router`'s `TokenBuilder` tries to strip privileges down for a specific node execution but notices the project's master token doesn't even possess the requested privilege.
**Fix:** Run `sync-policy` for the project and **restart the project's web service**.

### "Shield: SyncProjectPolicy denied — invalid token"
**Symptom:** The `sync-policy` command fails with a cryptographic verification error.
**Cause:** The `SHIELD_MASTER_KEY` provided in the environment variable does not match the key that `contextunity.shield` was started with, or `contextunity.shield` was started without the master key and is in an inconsistent PKI state.
**Fix:** Verify `SHIELD_MASTER_KEY` matches the `.env.services` or `services/shield/.env` configuration, and ensure Shield was started successfully.

### "gRPC connection failed: StatusCode.UNAVAILABLE"
**Symptom:** The Sync CLI cannot reach Shield.
**Cause:** Shield is not running or `CU_SHIELD_GRPC_URL` is configured incorrectly.
**Fix:** Ensure Shield is running (e.g., via `./infrastructure/scripts/start_contextunity_services.sh shield` or `uv run python -m contextunity.shield`) and the port matches the environment variable.

## Token Attenuation Internals

Tokens start with broad policies (e.g., `tool:*`) and are systematically stripped down to specific execution scopes (e.g., `tool:medical_sql`) just before a LangGraph node executes an LLM call.

- **Storage:** Shield parses the tool names from `contextunity.project.yaml` (stripping execution suffixes like `:execute`) and stores the base string in `shield.db`.
- **Validation:** When `contextunity.router` wraps a graph node, it takes the project's broad Token and attempts to build an "Execution Token". If the exact requested capability (or a wildcard prefix like `tool:*`) exists in the broad Token, the Execution Token is successfully minted with the reduced scope.
---


# ContextUnity Project Registration Flow

The registration flow bridges the gap between an independent project application (e.g. Django) and the central ContextUnity infrastructure (`contextunity.router`, `contextunity.shield`).

When a project starts, it has a local `contextunity.project.yaml` manifest. The goal of registration is to securely notify the infrastructure about the project's identity, its allowed tools, and graph configurations.

There are two primary operation modes dictating how this flow works:

## 1. Open-Source Mode (HMAC-based)

In environments without `contextunity.shield`, projects rely on a shared symmetric key (`CU_PROJECT_SECRET`).

**Flow:**
1. **Bootstrap:** Project application calls `register_and_start` via the SDK.
2. **Key Loading:** SDK reads `CU_PROJECT_SECRET` from the environment.
3. **Registration:** SDK sends a gRPC `RegisterManifest` stream to `contextunity.router`.
4. **Authentication:** `contextunity.router` receives `x-context-token`, verifies it using the HMAC secret configured in its own environment, and registers the project's manifest in memory.
5. **Execution:** All subsequent requests (like LLM execution tasks) are signed via HMAC.

⚠️ **Limitations:** This mode lacks token attenuation, strict policy enforcement, and auditability.

## 2. Enterprise Mode (Shield / Ed25519)

When `contextunity.shield` is deployed, the system transitions to a zero-trust, capability-based security model using asymmetric cryptography (Ed25519). 

### Phase A: Administrative Policy Sync (The Pre-requisite)
Changing `contextunity.project.yaml` is not enough. The project's policy MUST be synchronized with `contextunity.shield`'s database by an administrator.

**How it works seamlessly via Ansible:**
We use a dedicated ansible playbook (`shield_register.yml`) executed on the `cu-shield` host itself where TLS certificates and `SHIELD_MASTER_KEY` are securely available.
From the project repository, you simply run:
```bash
./deploy.sh shield_register_project
```
Under the hood, this mints a transient administrative token and runs `uv run python -m contextunity.core.cli.admin sync-policy /path/manifest.yaml` via gRPC (over TLS) to `contextunity.shield`, storing the 15+ permissions natively.

### Phase B: Runtime Registration Flow
Once the policy is synced, the project can start safely:
1. **Initial Bootstrap:** Project SDK calls `register_and_start`.
2. **Session Minting:** Because `services.shield.enabled` is `true` in the manifest, the SDK makes a gRPC call to `contextunity.shield` to `IssueSessionToken`.
3. **Token Issuance:** `contextunity.shield` checks its database (populated in Phase A), signs an Ed25519 Session Token, and returns it to the project.
4. **Router Registration:** The SDK sends `RegisterManifest` to `contextunity.router` using the new Session Token in the `authorization` header.
5. **Transitive Trust:** `contextunity.router` extracts the Ed25519 token (kid format: `project:session-vN`). It recognizes Enterprise mode, fetches the public key from `contextunity.shield` (if not cached), and verifies the signature. 
   *(Note: The legacy `x-context-token` is still sent for identity enrichment, but the interceptors intelligently bypass HMAC warnings in Enterprise mode due to transitive trust).*
6. **Execution:** Nodes inside `contextunity.router` generate properly attenuated child tokens for individual tools before executing them via bidirectional streams.

## Common Debugging Scenarios

### "No HMAC secret found for project" (Warning log on Router)
If you see this warning during Enterprise startup, it means the `contextunity.router` interceptor incorrectly fell back into the HMAC path instead of honoring the Ed25519 session token. Check that `contextunity.core/security/interceptors.py` properly identifies the `kid` version as `session` and applies transitive trust to the identity token.

### "sqlite3.OperationalError: attempt to write a readonly database"
**Symptom:** `sync-policy` fails on the Shield host.
**Fix:** The `shield.db` file (and its directory) belongs to `root` but `contextunity.shield` runs as the `contextunity` user. Fix permissions:
`chown contextunity:contextunity /opt/contextunity.shield/data/shield.db && chmod 660 /opt/contextunity.shield/data/shield.db`

### "Delegation violation: requested permissions exceed parent scope"
**Symptom:** AI Analyst fails suddenly while trying to call a tool (e.g. `tool:medical_sql:execute`).
**Cause:** The policy inside Shield database is outdated. It lacks the newly appended tool from the project manifest.
**Fix:** Run `./deploy.sh shield_register_project` to update the permissions in Shield, then **restart the project web service** to flush its cached session token.
