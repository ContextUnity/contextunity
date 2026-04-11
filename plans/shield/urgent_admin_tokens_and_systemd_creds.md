# URGENT: Shield Admin Tokens & systemd-creds Migration

> **Priority**: 🔴 URGENT  
> **Status**: 📋 PLANNED  
> **Created**: 2026-04-11  
> **Scope**: cu.shield (primary), all services (systemd-creds)

---

## Problem Statement

Currently, **every** administrative operation on Shield (changing project permissions, rotating HMAC, viewing policy) requires `SHIELD_MASTER_KEY` in the CLI process environment. This creates two issues:

1. **Deployment coupling**: Project deploy scripts must store `SHIELD_MASTER_KEY` in their Ansible vault — a master secret that can decrypt the entire Shield database.
2. **systemd-creds incompatibility**: We plan to migrate secrets from `.env` files to `systemd-cred` (encrypted credentials readable only by the service process). Once migrated, the CLI process won't have access to `.env` at all.

---

## Part 1: Project Admin Tokens in Shield

### 1.1 Concept

Introduce a **third trust tier** — a per-project admin credential that sits between the master key and the runtime HMAC:

| Tier | Credential | Can Do | Holder |
|------|-----------|--------|--------|
| **Master** | `SHIELD_MASTER_KEY` | Create/delete projects, rotate master key, encrypt DB | Shield daemon only (systemd-cred) |
| **Project Admin** | `admin_token` (per-project, HMAC-signed) | Set permissions, rotate HMAC, view policy for **scoped projects only** | Project deploy pipeline (Ansible vault) |
| **Runtime** | `CU_PROJECT_SECRET` (HMAC) | `IssueSessionToken`, runtime auth | Project backend (.env / systemd-cred of the project) |

The admin token is generated during `project-create` (which requires master-level access) and returned to the administrator alongside `CU_PROJECT_SECRET`. It is stored in the project's Ansible vault — never in Shield's vault.

### 1.2 Database Changes

Add `admin_token_hash` column to `project_keys` table:

```sql
ALTER TABLE project_keys ADD COLUMN admin_token_hash TEXT;
-- SHA-256 hash of the admin token. Shield never stores the raw token.
```

> [!IMPORTANT]  
> Store only the **hash** (SHA-256). The raw admin token is returned once at `project-create` and never stored. Shield verifies by hashing the presented token and comparing. This means a DB leak does NOT compromise admin tokens.

### 1.3 Admin Token Format

```
shield-admin:{project_id}:{random_32_bytes_b64}
```

- Prefixed for easy identification in logs
- Scoped to a single `project_id` at creation (multi-project is a future extension — keep it simple)
- 32 bytes of entropy (same as HMAC secrets)

### 1.4 gRPC: `AdminManagePolicy` RPC

Reuse `SyncProjectPolicy` RPC (already exists in `shield.proto`). The handler authenticates via the `authorization` header:

```python
# In pki.py — sync_project_policy handler (currently deprecated, will be restored)

async def sync_project_policy(self, request, context):
    """Admin-authenticated policy management.
    
    Auth: Bearer shield-admin:{project_id}:{secret}
    Payload: { project_id, action, permissions?, hmac_secret? }
    Actions: "set_permissions", "rotate_hmac", "view_policy"
    """
    admin_token = _extract_bearer(context)
    project_id, error = self._verify_admin_token(admin_token)
    if error:
        return error
    
    payload = _parse(request)
    action = payload.get("action", "")
    req_project = payload.get("project_id", "")
    
    if req_project != project_id:
        return self._respond({"error": "forbidden", "message": "Token scoped to different project"})
    
    match action:
        case "set_permissions":
            perms = payload.get("permissions", [])
            policy = self._db.update_policy(project_id, only_permissions=perms)
            return self._respond({"status": "ok", "allowed_permissions": list(policy.allowed_permissions)})
        case "rotate_hmac":
            new_secret = self._db.reset_hmac(project_id)
            return self._respond({"status": "ok", "new_hmac_secret": new_secret})
        case "view_policy":
            policy = self._db.get_policy(project_id)
            return self._respond({...policy fields...})
        case _:
            return self._respond({"error": "unknown_action"})
```

> [!TIP]  
> This reuses `ShieldDB.update_policy()`, `ShieldDB.reset_hmac()`, and `ShieldDB.get_policy()` — zero new DB code. The only new method is `_verify_admin_token()` which hashes the input and checks against `admin_token_hash` in `project_keys`.

### 1.5 `_verify_admin_token()` Implementation

```python
def _verify_admin_token(self, token_str: str) -> tuple[str, ContextUnit | None]:
    """Verify admin token. Returns (project_id, error_response_or_None)."""
    if not token_str or not token_str.startswith("shield-admin:"):
        return "", self._respond({"error": "unauthenticated"})
    
    parts = token_str.split(":", 2)  # shield-admin:{project_id}:{secret}
    if len(parts) != 3:
        return "", self._respond({"error": "invalid_token_format"})
    
    project_id = parts[1]
    token_hash = hashlib.sha256(token_str.encode()).hexdigest()
    
    conn = self._db._conn()
    row = conn.execute(
        "SELECT admin_token_hash FROM project_keys WHERE project_id = ?",
        (project_id,),
    ).fetchone()
    conn.close()
    
    if not row or not row[0]:
        return "", self._respond({"error": "no_admin_token"})
    
    if not hmac.compare_digest(row[0], token_hash):
        return "", self._respond({"error": "invalid_admin_token"})
    
    return project_id, None
```

### 1.6 CLI Changes

#### `contextshield project-create` (existing, extended)

After creating the project, generate and return the admin token:

```
✅ Project 'nszu' created successfully.
   Key ID (kid):    nszu:session-v1
   HMAC Secret:     abc123...  <-- ADD TO PROJECT .env AS CU_PROJECT_SECRET
   Admin Token:     shield-admin:nszu:xyz789...  <-- ADD TO PROJECT ANSIBLE VAULT
```

#### `contextshield project-policy` (existing, extended)

Add `--admin-token` flag for gRPC-authenticated remote operations:

```bash
# Local mode (runs from Shield host, auto-loads .env — current behavior)
contextshield project-policy nszu --set brain:read,brain:write

# Remote mode (from any host, authenticates via admin token)
contextshield project-policy nszu --set brain:read,brain:write \
  --admin-token shield-admin:nszu:xyz789...
```

When `--admin-token` is provided, CLI connects via gRPC to the Shield daemon. No `SHIELD_MASTER_KEY` needed.

#### New: `contextshield admin-create <project_id>`

Generate a new admin token for an existing project (replaces old one). Requires local DB access (master-level).

```bash
$ contextshield admin-create nszu
🔑 New admin token for 'nszu':
   shield-admin:nszu:abc123...  <-- ADD TO ANSIBLE VAULT
⚠️  Previous admin token is now INVALID.
```

#### New: `contextshield admin-delete <project_id>`

Revoke the admin token for a project (delete hash from DB). Requires local DB access.

```bash
$ contextshield admin-delete nszu
🗑️  Admin token revoked for 'nszu'. Remote policy management disabled.
```

### 1.7 `mise.toml` Changes (Shield)

```toml
[tasks.admin-create]
description = "Generate admin token for remote policy management (e.g. mise run admin-create <project_id>)"
run = "uv run contextshield admin-create"

[tasks.admin-policy]
description = "Manage project policy via admin token (e.g. mise run admin-policy <project_id> --set <perms> --admin-token <token>)"
run = "uv run contextshield project-policy"

[tasks.admin-delete]
description = "Revoke admin token for a project (e.g. mise run admin-delete <project_id>)"
run = "uv run contextshield admin-delete"
```

Remove obsolete `project-sync` task.

### 1.8 Ansible Playbook Update (`shield_register.yml`)

```yaml
- name: Apply policy via admin token (no master key needed)
  ansible.builtin.command: >
    uv run contextshield project-policy {{ project_id }}
    --set {{ shield_permissions }}
    --admin-token {{ vault_nszu_admin_token }}
  delegate_to: localhost  # Runs FROM the deploy host, not ON Shield host
```

> [!IMPORTANT]  
> With admin tokens, the playbook no longer needs SSH access to the Shield host. It can run from any host that has gRPC connectivity to Shield. However, `CU_SHIELD_GRPC_URL` must be set or passed via `--shield-url`.

### 1.9 `contextunity-core validate` Update

```
🛡️  Shield Policy Command:
   contextshield project-policy nszu \
     --set brain:read,brain:write,router:execute \
     --admin-token $SHIELD_ADMIN_TOKEN

   Set SHIELD_ADMIN_TOKEN in your project's Ansible vault.
   Generate with: contextshield admin-create nszu (on Shield host)
```

### 1.10 Files to Modify

| File | Change |
|------|--------|
| `shield/db/core.py` | Add `admin_token_hash` to schema migration |
| `shield/db/pki.py` | Generate admin token in `create_project()`, add `set_admin_token()`, `delete_admin_token()` |
| `shield/db/models.py` | Add `admin_token_hash` to `ProjectKeyRecord` |
| `shield/service/handlers/pki.py` | Restore `sync_project_policy` with admin token auth, add `_verify_admin_token()` |
| `shield/cli.py` | Add `--admin-token` to `project-policy`, add `admin-create` + `admin-delete` commands |
| `shield/admin.py` | Minimal gRPC client for `--admin-token` mode (reuse existing pattern) |
| `shield/.mise.toml` | Add `admin-create`, `admin-policy`, `admin-delete` tasks; remove `project-sync` |
| `core/cli/validate.py` | Update Shield hint to reference `--admin-token` |
| `nszu/.../shield_register.yml` | Use `--admin-token` from vault |
| `secrets.yml.example` | Add `vault_nszu_admin_token` example |

---

## Part 2: systemd-creds Migration (All Services)

### 2.1 Overview

Replace `.env` files with `systemd-creds` encrypted credentials. Each secret is stored as an encrypted file under `/etc/credstore.encrypted/` and injected into the service at runtime via `/run/credentials/<unit>/`.

> [!NOTE]  
> Non-secret config (ports, URLs, log levels) remains in a plaintext `.env` — only actual secrets move to `systemd-creds`. This keeps the migration incremental and debuggable.

### 2.2 Secret Inventory Per Service

| Service | Secrets (move to creds) | Config (stays in .env) |
|---------|------------------------|----------------------|
| **Shield** | `SHIELD_MASTER_KEY`, `SHIELD_ENCRYPTION_KEY` | `SHIELD_DB_PATH`, `SHIELD_SECRET_BACKEND`, ports |
| **Brain** | (none currently) | `BRAIN_DATABASE_URL`, `BRAIN_PORT`, `REDIS_URL` |
| **Router** | `REDIS_SECRET_KEY`, `CU_PROJECT_SECRET` | `ROUTER_PORT`, `CU_BRAIN_GRPC_URL`, model config |
| **Worker** | `REDIS_SECRET_KEY` | `WORKER_PORT`, `TEMPORAL_HOST` |
| **View** | `DJANGO_SECRET_KEY`, `CU_PROJECT_SECRET`, `REDIS_SECRET_KEY` | `VIEW_PORT`, URLs, `LANGFUSE_*` |
| **Zero** | (TBD) | ports, URLs |

### 2.3 systemd-creds Primer

```bash
# Encrypt a secret (on the target host, bound to TPM2 or host key)
echo -n "my-secret-value" | systemd-creds encrypt --name=shield_master_key - /etc/credstore.encrypted/shield_master_key

# In the systemd unit:
[Service]
LoadCredentialEncrypted=shield_master_key:/etc/credstore.encrypted/shield_master_key

# The service reads it at runtime:
# /run/credentials/contextunity-shield.service/shield_master_key
```

### 2.4 Service Config Changes

Each service's `config.py` / `load_*_config()` must check systemd credential paths first, then fall back to env vars:

```python
def _read_credential(name: str) -> str | None:
    """Read a systemd-creds credential if available."""
    # systemd places credentials at /run/credentials/<unit>/<name>
    # The unit name is in CREDENTIALS_DIRECTORY env var
    cred_dir = os.environ.get("CREDENTIALS_DIRECTORY")
    if not cred_dir:
        return None
    cred_path = Path(cred_dir) / name
    if cred_path.is_file():
        return cred_path.read_text().strip()
    return None


def load_shield_config() -> ShieldConfig:
    base_config = load_shared_config_from_env()
    return ShieldConfig(
        **base_config.model_dump(),
        shield_master_key=_read_credential("shield_master_key") or os.getenv("SHIELD_MASTER_KEY", ""),
        # ... rest unchanged, secrets check cred first ...
    )
```

> [!TIP]  
> Put `_read_credential()` in `contextunity.core.config` so all services share it. The function is ~10 lines.

### 2.5 Ansible Changes

#### New: `credstore.yml` task (per-service)

```yaml
- name: "{{ svc }} - Encrypt credentials"
  block:
    - name: Write credential to encrypted store
      shell: |
        echo -n "{{ item.value }}" | systemd-creds encrypt \
          --name={{ item.name }} - \
          /etc/credstore.encrypted/{{ svc }}_{{ item.name }}
      loop: "{{ svc_cfg.credentials | default([]) }}"
      no_log: true
  when: svc_cfg.credentials is defined
```

#### Updated `service.j2` template

```ini
[Service]
# Non-secret config
EnvironmentFile={{ svc_install_dir }}/.env

# Encrypted secrets (systemd-creds)
{% for cred in svc_cfg.credentials | default([]) %}
LoadCredentialEncrypted={{ cred.name }}:/etc/credstore.encrypted/{{ svc }}_{{ cred.name }}
{% endfor %}
```

#### Updated `deploy_service.yml` config

```yaml
# In group_vars or service config:
cu_services:
  shield:
    credentials:
      - { name: shield_master_key, value: "{{ vault_shield_master_key }}" }
      - { name: shield_encryption_key, value: "{{ vault_shield_encryption_key }}" }
    # .env template only has non-secret config now
```

### 2.6 Migration Strategy

> [!WARNING]  
> This must be done incrementally. The `_read_credential()` fallback ensures services work with BOTH `.env` and `systemd-creds` during the transition.

1. **Phase 1**: Add `_read_credential()` to `cu.core.config`. All services gain credential reading capability with zero behavioral change (env vars still work).
2. **Phase 2**: Deploy Shield with systemd-creds first (most critical service). Validate.
3. **Phase 3**: Deploy Router + Worker with systemd-creds. Validate.
4. **Phase 4**: Deploy View with systemd-creds. Validate.
5. **Phase 5**: Remove `.env` auto-load fallback from Shield CLI (admin tokens handle remote ops).

### 2.7 Files to Modify

| File | Change |
|------|--------|
| `core/src/contextunity/core/config.py` | Add `_read_credential()` helper |
| `shield/config.py` | Use `_read_credential()` for `shield_master_key`, `shield_encryption_key` |
| `router/config.py` | Use `_read_credential()` for `redis_secret_key` |
| `worker/config.py` | Use `_read_credential()` for `redis_secret_key` |
| `view/config/settings.py` | Use `_read_credential()` for `DJANGO_SECRET_KEY`, `CU_PROJECT_SECRET` |
| `infrastructure/ansible/roles/cu_service/templates/service.j2` | Add `LoadCredentialEncrypted` directives |
| `infrastructure/ansible/roles/cu_service/tasks/deploy_one.yml` | Add credential encryption task |
| `infrastructure/ansible/roles/cu_service/tasks/credstore.yml` | **[NEW]** Credential encryption logic |
| All `*.env.j2` templates | Remove secret values, keep only non-secret config |

---

## Execution Order

```
Part 1 (Admin Tokens)              Part 2 (systemd-creds)
─────────────────────              ──────────────────────
1. DB schema migration             
2. create_project + admin token    
3. _verify_admin_token             
4. Restore SyncProjectPolicy       
5. CLI: admin-create, admin-delete 
6. CLI: --admin-token flag         
7. mise.toml cleanup               
8. validate.py hint update         
9. Ansible playbook update         
                                   10. _read_credential() in core
                                   11. Shield config migration
                                   12. service.j2 template update
                                   13. Ansible credstore task
                                   14. Router/Worker/View migration
                                   15. Remove .env auto-load from CLI
```

> [!CAUTION]  
> Step 15 (remove `.env` auto-load) must come AFTER step 6 (`--admin-token`) is deployed and all project vaults have admin tokens. Otherwise remote policy management breaks.

---

## Verification Plan

### Automated Tests

```bash
# Unit: admin token generation, hashing, verification
uv run --directory services/shield pytest tests/ -k "admin_token" -v

# Integration: gRPC SyncProjectPolicy with admin token
uv run --directory services/shield pytest tests/ -k "sync_policy_admin" -v

# Architecture conformance (no os.getenv for managed secrets)
uv run pytest tests/test_architecture_conformance.py -v
```

### Manual Verification

1. `contextshield project-create test-project` → verify admin token is printed
2. `contextshield project-policy test-project --set brain:read --admin-token <token>` → verify remote policy change
3. `contextshield admin-delete test-project` → verify token revocation
4. On staging: deploy Shield with `systemd-creds`, verify `journalctl -u contextunity-shield` shows `encryption enabled`
5. On staging: verify `cat /opt/contextunity/shield/.env` no longer contains `SHIELD_MASTER_KEY`
