---
title: "ContextUnity Security Model"
doc_type: architecture
---

# ContextUnity Security Model

This document describes the design, architecture, and configuration of the ContextUnity security model, including per-project isolation, HMAC vs Shield signing, Shield secret access, and prompt integrity.

**Runtime posture:** Local/Production and Shield disabled/enabled form four
explicit postures with the same RPC shapes and different admitted authorities.
See [ADR-0017](../adr/0017-auth-runtime-postures-and-signed-project-binding.md).

> [!IMPORTANT]
> - INV-SECURITY-FAIL-CLOSED-AUTH: Every protected service RPC verifies the caller — via [`ServicePermissionInterceptor`](../../packages/core/src/contextunity/core/security/interceptors.py) on standard gRPC surfaces, or handler-owned authentication on protected Shield PKI/policy RPCs (excluding unauthenticated public-key lookup `GetProjectPublicKey`) and Router [`RegisterManifest`](../../services/router/src/contextunity/router/service/mixins/registration.py) — and enforces the operation's required permission plus its operation-specific authority check: request tenant scope ([`can_access_tenant`](../../packages/core/src/contextunity/core/tokens.py)) on domain RPCs, signed project binding ([`resolve_verified_project_binding`](../../packages/core/src/contextunity/core/auth_posture.py)) on token-bound infrastructure boundaries under ADR-0017, or project-admin bearer verification against the stored credential hash and requested project match on Shield policy administration (`SyncProjectPolicy`).
> - INV-DJANGO-MCP-EXPLICIT-AUTH: The Django MCP endpoint admits a `POST` only through [`check_mcp_post`](../../packages/django/src/contextunity/django/tools/auth.py), which requires an allowed `Host` and `Content-Type: application/json`, and a same-origin or trusted `Origin` when that header is present, then the dedicated `CU_DJANGO_MCP_BEARER` or a staff session with Django CSRF verification (or the host's own verifier under the same guards). A bearer client may omit `Origin`; a session request over HTTPS without `Origin` needs a matching HTTPS `Referer`. The endpoint never reads `CU_PROJECT_SECRET`, rejects Django's `SECRET_KEY` as a bearer before any verifier runs, and serves unauthenticated requests to loopback clients only.

## Key symbols and inputs/outputs

| Symbol | Role | Inputs / Outputs |
|---|---|---|
| [`ServicePermissionInterceptor`](../../packages/core/src/contextunity/core/security/interceptors.py) | Unified gRPC authz interceptor | gRPC metadata + `rpc_permission_map` -> verified token context or `UNAUTHENTICATED`/`PERMISSION_DENIED` (protected bypassed Shield PKI/policy RPCs authenticate inside `PKIHandler`; `GetProjectPublicKey` returns public verifier material without caller auth) |
| [`resolve_auth_runtime_posture`](../../packages/core/src/contextunity/core/auth_posture.py) | Deployment x Shield posture matrix | `(local_mode, shield_enabled)` -> [`AuthRuntimePosture`](../../packages/core/src/contextunity/core/auth_posture.py) |
| [`resolve_verified_project_binding`](../../packages/core/src/contextunity/core/auth_posture.py) | Post-signature project binding check | `(token, authority, verifier_project_id, allow_legacy_project)` -> bound project identity |
| [`build_verifier_backend`](../../packages/core/src/contextunity/core/security/backend_resolver.py) | Token `kid` verifier factory | Raw token string + Shield config -> HMAC/Ed25519 verifier backend or `None` when rejected/unresolvable |
| [`TokenBuilder`](../../packages/core/src/contextunity/core/tokens.py) | Root/attenuated token builder | Principal, tenant, permissions -> `ContextToken` object; signed wire serialization is owned by [`serialize_token`](../../packages/core/src/contextunity/core/token_utils/serialization.py) |
| [`can_access_tenant`](../../packages/core/src/contextunity/core/tokens.py) | Request tenant scope guard | `(tenant_id)` -> `bool` enforced by service handlers on domain RPCs (e.g., Brain `QueryCells` / `SearchCells`) |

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
The Worker issues one session per job tenant (INV-WORKER-SESSION-TENANT-SCOPED):
[`create_brain_client`](../../services/worker/src/contextunity/worker/core/brain_token.py)
and `create_router_client` accept exactly one tenant from the configured
Worker scope, and each session allows only that tenant, so Router and Brain
never receive a multi-tenant Worker session. Sessions are cached per
configured tenant; multi-tenant or out-of-scope requests fail closed.
Per-call attenuation and refresh then use that parent Shield session. Missing
manifest, bootstrap secret, Shield URL, tenant scope, policy, or Shield
availability fails closed. Shield selection never comes from a parallel env
mode flag.

For the Compose stack, Shield authority data is stored at
`/data/shield/shield.db` beside the persisted master key. Run administrative
commands through `bash infrastructure/docker/shield-cli.sh ...`; the wrapper
loads the same master key inside the container, so CLI and server cannot open
the authority database with different encryption contexts. Key migration and
rotation require a stopped Shield; see
[Encryption keys](shield-service.md#encryption-keys).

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
| **Bootstrap project auth** | `AuthBackend.get_auth_metadata` and `TokenBuilder.mint_root` | SDK clients that bootstrap before making service calls |
| **Verified caller token** | `extract_and_verify_token_from_http_request` or `extract_and_verify_token_from_grpc_metadata`; Forge uses [`resolve_context_token_from_bearer`](../../services/forge/src/contextunity/forge/auth/operator_bearer.py), which also checks project binding and revocation | Authenticated HTTP and gRPC handlers |
| **Platform service identity** | `get_brain_service_token` applies the service permission map | Router, Worker, and Commerce calls to Brain |

### Token minting boundaries

Extensions and Commerce use SDK bootstrap or the verified token attached to an authenticated request. Forge forwards the operator bearer from its authenticated CLI flow. Router and Commerce Brain clients use their tenant-scoped service-token helpers; callers must not construct a less-scoped replacement token.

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
`ContextToken` carries caller identity, authorized tenants, and permissions.
`TokenBuilder` and the SDK bootstrap path mint tokens; authenticated handlers
use `extract_and_verify_token_from_http_request` or
`extract_and_verify_token_from_grpc_metadata` to verify the caller. Service
callers use their tenant-scoped service-token helpers. The current Router and
Worker execution permissions are `Permissions.ROUTER_EXECUTE` and
`Permissions.WORKER_EXECUTE`.

See [Project and tenant registration](project-tenant-registration.md) for the
registration and tenant-scope rules.

### Token identity

[`token_utils/identity.py`](../../packages/core/src/contextunity/core/token_utils/identity.py)
owns token identity. A UUID identifies a token; the signature, expiry, and
authorization checks authenticate it.

- `TokenBuilder.mint_root` issues a canonical lowercase UUIDv4 `token_id` with
  the signed `token_kind` `root`. `attenuate` preserves both.
- `mint_service_token` issues the `service` kind with `iat`. Its stable service
  identity keys the cache (with permissions, tenants, and project binding) and
  is signed as `service:{identity}` provenance. A cache hit returns the same
  token; each new issuance receives a new UUIDv4. Brain derives the
  `producer_source_type` of a `*-brain-service` writer from that provenance, or
  from `token_id` for a kind-less token during the legacy window; `_doc` writes
  with `docs:write` are `documentation`.
- `token_kind` is one of `root`, `session`, `service`. A token carrying a kind
  requires a canonical UUIDv4. An unknown kind fails verification.
- A payload without `token_kind` is admitted with a UUIDv4, or, while the
  code-owned `LEGACY_TOKEN_ID_COMPAT_ENABLED` is true, with a legacy ID of 1-128
  ASCII letters, digits, or `._:@/-`, starting with a letter or digit. The
  verified ID is kept verbatim.
- An Engram service binding requires a UUIDv4 and a `service` or absent kind.
- `resolve_verified_project_binding` ties the signed kind to the verifying key
  family. A Shield project key admits `session` only (or, during the legacy
  window, a kind-less `session:{project_id}:{unix_ts}` ID naming that project).
  Platform HMAC never admits `session`.
- A token with the `session` kind is admitted only with `ProjectBound`, a finite
  `iat`, a finite `exp_unix`, and a non-blank `revocation_id`.
- Shield session renewal and project key rotation reject a parent session whose
  present `iat` is non-finite, whether or not a project epoch is stored.
- Shield `IssueSessionToken` issues a new UUIDv4 `token_id`, the `session` kind,
  `ProjectBound`, a precise `iat`, and a separate
  `session:{project_id}:{random}` `revocation_id`.

### Synchronous verification helpers

[`verify_token_string`](../../packages/core/src/contextunity/core/token_utils/serialization.py),
`extract_and_verify_token_from_grpc_metadata`, and
`extract_and_verify_token_from_http_request` return `None` for an invalid
signature or payload, a non-finite `exp_unix`, or an expired token. The HTTP
helper also rejects an expired `request.context_token`. Only
`ServicePermissionInterceptor` and the local operator mint self-check pass
`allow_expired=True`; the interceptor then enforces expiry itself with a
distinct `token expired` denial.

These helpers do not check revocation. Revocation is enforced by
`ServicePermissionInterceptor` and the Forge HTTP verifier through
`is_token_revoked`, and by Shield `IssueSessionToken` and `RotateProjectKey`
for a session bearer. A handler that verifies
a token only through a synchronous helper accepts a revoked but unexpired token.

### Shield policy administration

`SyncProjectPolicy` with a `shield-admin:{project}` token is attenuation-only:
`set_permissions` and `set_tenants` may keep or narrow the stored ceiling (the
project's own tenant is always allowed), and any added entry fails with
`PERMISSION_DENIED`. Widening a permission or tenant ceiling is a platform-operator
action through the local `contextshield project-policy` CLI, which writes the
Shield database directly. See [Shield service](shield-service.md) and
[Shield policy sync](../runbooks/shield-policy-sync.md).

### Revocation vs Key Resolution

Redis-backed revocation and signing-key resolution intentionally have different
failure semantics:

- **Revocation checks fail closed.** Once either check below is needed, Redis
  must be reachable; missing Redis, missing `redis[async]`, timeouts, and
  transport errors all treat the token as revoked. The only exception is
  explicit `local_mode` without Redis, where revocation is skipped for local
  development.
- **Two independent revocation checks use the same Redis client session**
  (`contextunity.core.security.backend_resolver.is_token_revoked`):
  1. **Explicit per-token revocation** — if a token has a `revocation_id`, its
     denylist entry (`contextunity:revoked:{revocation_id}`) is checked.
  2. **Per-project epoch (revoke-all)** — a token with the signed `session`
     kind is revoked if `token.iat` is before the
     `contextunity:epoch:{project_id}` watermark of its `ProjectBound` project,
     and is revoked outright without that binding or a finite `iat`. A kind-less
     legacy session takes the project from its `session:` ID; it is revoked when
     a signed binding names another project, and skips this check without `iat`. This gives an O(1) "revoke all
     outstanding session tokens for this project" without enumerating tokens or
     rotating keys. Bumped via the `revoke_all` action on `SyncProjectPolicy`
     (see [Shield policy sync](../runbooks/shield-policy-sync.md)).
  When both checks apply, the code awaits separate `EXISTS` and `GET` commands.
  Tokens with neither a `revocation_id` nor a session epoch check are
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
| `router:execute` | Project → Router | Execute an authorized Router request |
| `tools:register:{project_id}` | Project → Router startup | Register tools for THIS project |
| `tool:{name}` or `tool:{name}:{scope}` | Project tool token | Grant access to one named tool, optionally with a scope |
| `tool:*` | ⚠️ Avoid in prod | All tools (logs warning) |
| `brain:read` | Any service reading Brain | Read knowledge/traces |
| `trace:read` / `trace:write` | Trace readers / writers | Read or write tenant-scoped Execution Trace records |

---

## Prompt Source & Integrity
Prompt handling has two explicit modes. Both compute `prompt_version` from prompt text and record `prompt:{llm_name}:{version}` in execution traces.

### No-Shield Mode

1. **SDK Bootstrap** (`sign_prompt_integrity` in `sdk/bootstrap/manifest.py`): after `prompt_ref` resolution, each main prompt is hashed (`prompt_version`) and HMAC-signed (`prompt_signature`) with `CU_PLATFORM_SECRET`; `prompt_variants_ref` texts are hashed into `prompt_variants_versions`. Resolved text stays outside the validated manifest until the registration bundle is generated.
2. **RegisterManifest** sends resolved prompt text plus signature to Router.
3. **SecureNode** verifies `prompt_signature` against the runtime prompt text before LLM invocation. Mismatch raises `TamperDetectedError` → `grpc.StatusCode.ABORTED`.

### Shield Mode

1. A project enables Shield explicitly with `services.shield.enabled: true` and `CU_SHIELD_GRPC_URL`.
2. SDK bootstrap publishes canonical node prompts to Shield at `{project_id}/prompts/{graph_key}/{node_name}` (`{project_id}/prompts/{node_name}` for a flat `router.graph.nodes` manifest), and each variant under its node path as `/{variant}`, for every `allowed_tenants` entry, using only coarse `shield:secrets:write`.
3. SDK strips resolved main and variant text from the Router registration bundle and keeps the refs and versions. Router's [`resolve_node_prompt`](../../services/router/src/contextunity/router/cortex/prompt_source.py) reads the main node path; variant sub-prompts reach graph execution only through inline graph config, so they are unavailable to nodes in Shield mode.
4. Router attenuates execution tokens per node to the effective tenant set, project-qualified `agent_id=node:{project_id}:{node_name}`, and coarse `shield:secrets:read`.
5. Router fetches the prompt from Shield using the explicitly active request tenant. If no tenant is selected, the effective scope must contain exactly one tenant; empty, ambiguous, or out-of-scope resolution fails closed.
6. Shield permits prompt reads only when tenant scope matches, verified token `project_id` owns the prompt path, and `agent_id` matches the owning node. No prompt-specific read permission is required.
7. Router verifies the fetched prompt hash against `prompt_version` before invoking the LLM.

API-key reads remain stricter than prompt reads: Shield requires `shield:secrets:read:{tenant}/api_keys/{suffix}` for API-key paths, and it matches the `api_keys` segment case-insensitively. Bootstrap writes remain coarse (`shield:secrets:write`) so Shield project policy does not need per-path write permissions.

---

## Data-scope confinement

- **Router GCS tools**: [`gcs_upload`](../../services/router/src/contextunity/router/modules/tools/gcs_tools.py),
  `gcs_download`, and `gcs_list` treat agent-supplied paths as relative to `{tenant}/{project}/`, derived from
  the verified execution token's single tenant and `ProjectBound` binding.
  Absolute, traversal, empty-segment, and backslash paths are rejected; a token
  without a project binding or a single concrete tenant fails closed. `gcs_list`
  returns names relative to that scope.
- **Brain conversation history**: `QueryConversationHistory` applies the user
  check to every projection for callers without `admin:read`. User-bound tokens
  are therefore refused the `older_than` and `trace_related` projections, which
  carry no user selector.

---

## Key Modules

- `contextunity.core.signing` owns signing backend protocols and implementations.
- `contextunity.core.tokens` defines `ContextToken`, `TokenBuilder`, and service token helpers.
- `contextunity.core.permissions` defines permission constants, scope checks, and service permission maps.
- `contextunity.core.token_utils` exposes HTTP and gRPC token extraction and verification helpers.
- `contextunity.core.security` owns the shared service permission interceptor.
- `contextunity.core.sdk.bootstrap` owns project registration and session bootstrap.
- `contextunity.core.sdk.prompt_integrity` owns prompt version and signature helpers.
- `contextunity.router.cortex.prompt_source` resolves Shield-backed prompts and checks `prompt_version`.
- `contextunity.router.cortex.secure_node` attenuates node tokens and verifies prompt integrity.
- `contextunity.shield.service.handlers.secrets` enforces Shield secret path and tenant access.
