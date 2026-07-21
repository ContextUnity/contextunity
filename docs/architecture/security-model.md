# ContextUnity Security Model

This document describes the design, architecture, and configuration of the ContextUnity security model, including per-project isolation, HMAC vs Shield signing, Shield secret access, and prompt integrity.

**Runtime posture:** Local/Production and Shield disabled/enabled form four
explicit postures with the same RPC shapes and different admitted authorities.
See [ADR-0017](../adr/0017-auth-runtime-postures-and-signed-project-binding.md).

## Authentication Postures (Always On)
Security is **always enforced** across the ecosystem. There is no toggle to disable authentication or verification.

| Posture | Authority | Isolation claim |
|---------|-----------|-----------------|
| Local, no Shield | `CU_PLATFORM_SECRET` HMAC | One shared local trust domain |
| Local with Shield | Platform HMAC on explicit local operator surfaces; Shield sessions for project runtime | Shield isolates project runtime |
| Production, no Shield | `CU_PLATFORM_SECRET` HMAC | One operator-owned trust domain; no isolation between root holders |
| Production with Shield | `CU_PROJECT_SECRET` bootstrap → Ed25519 Shield session | Project keys and policy isolate project runtime |

Autonomous Worker jobs use the same Shield bootstrap as Router registration:
project identity from `CU_MANIFEST_PATH` and an HMAC bootstrap proof are
exchanged through `IssueSessionToken` for a policy-bounded Ed25519 session.
Per-call attenuation and refresh then use that parent Shield session. Missing
manifest, bootstrap secret, Shield URL, tenant scope, policy, or Shield
availability fails closed. Shield selection never comes from a parallel env
mode flag.

For the Compose stack, Shield authority data is stored at
`/data/shield/shield.db` beside the persisted master key. Run administrative
commands through `bash infrastructure/docker/shield-cli.sh ...`; the wrapper
loads the same master key inside the container, so CLI and server cannot open
the authority database with different encryption contexts.

### Provisioning the No-Shield HMAC Root

`contextunity config init` generates and preserves `CU_PLATFORM_SECRET` for a
local installation. Production no-Shield deployments provision an independent
random value through their normal secret manager:

```bash
CU_PLATFORM_SECRET=<generated>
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

- **Revocation checks fail closed.** Once either check below is needed, Redis
  must be reachable; missing Redis, missing `redis[async]`, timeouts, and
  transport errors all treat the token as revoked. The only exception is
  explicit `local_mode` without Redis, where revocation is skipped for local
  development.
- **Two independent revocation checks share the same Redis round trip**
  (`contextunity.core.security.backend_resolver.is_token_revoked`):
  1. **Explicit per-token revocation** — if a token has a `revocation_id`, its
     denylist entry (`contextunity:revoked:{revocation_id}`) is checked.
  2. **Per-project epoch (revoke-all)** — Shield session tokens carry precise
     `iat` issue time and a session-shaped `token_id`
     (`session:{project_id}:{unix_ts}`) that identifies the project; a token is
     revoked if `token.iat` is before that project's
     `contextunity:epoch:{project_id}` watermark. This gives an O(1) "revoke all
     outstanding session tokens for this project" without enumerating tokens or
     rotating keys. Bumped via the `revoke_all` action on `SyncProjectPolicy`
     (see `docs/runbooks/shield-policy-sync.md`).
  Tokens with neither a `revocation_id` nor a session `token_id` + `iat` pair are
  non-revocable by this mechanism and skip Redis entirely (no per-request cost).
- **No-Shield RegisterManifest and prompt integrity use `CU_PLATFORM_SECRET`
  HMAC.** These tokens are typically not session tokens and are
  non-revocable unless they also carry a `revocation_id`.
- **Shield session tokens resolve Ed25519 public keys through Shield** on
  verification/key-refresh paths.
- In production, configure Redis/Shield revocation and key lookup explicitly so
  token validation does not depend on local-only fallback behavior.
- Revoking a token or bumping a project's epoch does **not** stop a leaked HMAC
  bootstrap secret from minting new session tokens — always pair revocation
  with `reset_hmac` on the project during incident response.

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

## Prompt Source & Integrity
Prompt handling has two explicit modes. Both compute `prompt_version` from prompt text and record `prompt:{llm_name}:{version}` in execution traces.

### No-Shield Mode

1. **SDK Bootstrap** (`sign_prompt_integrity` in `sdk/bootstrap/manifest.py`): after `prompt_ref` resolution, each prompt text is hashed (`prompt_version`) and HMAC-signed (`prompt_signature`) with `CU_PLATFORM_SECRET`.
2. **RegisterManifest** sends resolved prompt text plus signature to Router.
3. **SecureNode** verifies `prompt_signature` against the runtime prompt text before LLM invocation. Mismatch raises `TamperDetectedError` → `grpc.StatusCode.ABORTED`.

### Shield Mode

1. A project enables Shield explicitly with `services.shield.enabled: true` and `CU_SHIELD_GRPC_URL`.
2. SDK bootstrap publishes canonical node prompts to Shield at `{project_id}/prompts/{node_name}` for every `allowed_tenants` entry, using only coarse `shield:secrets:write`.
3. SDK strips resolved prompt text from the Router registration bundle and keeps `prompt_ref` + `prompt_version`.
4. Router attenuates execution tokens per node to the effective tenant set, project-qualified `agent_id=node:{project_id}:{node_name}`, and coarse `shield:secrets:read`.
5. Router fetches the prompt from Shield using the explicitly active request tenant. If no tenant is selected, the effective scope must contain exactly one tenant; empty, ambiguous, or out-of-scope resolution fails closed.
6. Shield permits prompt reads only when tenant scope matches, verified token `project_id` owns the prompt path, and `agent_id` matches the owning node. No prompt-specific read permission is required.
7. Router verifies the fetched prompt hash against `prompt_version` before invoking the LLM.

API-key reads remain stricter than prompt reads: Shield requires `shield:secrets:read:{tenant}/api_keys/{suffix}` for API-key paths. Bootstrap writes remain coarse (`shield:secrets:write`) so Shield project policy does not need per-path write permissions.

---

## Key Files & Key Paths
- `contextunity.core/signing.py`: AuthBackend, HmacBackend, SessionTokenBackend, get_signing_backend
- `contextunity.core/tokens.py`: ContextToken, TokenBuilder
- `contextunity.core/permissions/`: has_tool_access, Permissions constants
- `contextunity.core/token_utils/`: serialize_token, parse_token_string, verify_token_string
- `contextunity.core/security/interceptors.py`: ServicePermissionInterceptor (per-project verification)
- `contextunity.core/sdk/bootstrap/`: register_and_start, set_signing_backend, sign_prompt_integrity, Shield prompt publication
- `contextunity.core/sdk/prompt_integrity.py`: compute_prompt_version, sign_prompt, verify_prompt
- `contextunity.router/cortex/prompt_source.py`: Shield prompt fetch + `prompt_version` validation
- `contextunity.router/cortex/secure_node.py`: capability stripping, OSS prompt verification, Shield prompt token attenuation
- `contextunity.shield/service/handlers/secrets.py`: Shield secret namespace authorization
