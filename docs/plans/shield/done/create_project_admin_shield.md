# Shield Admin Token System

> **Priority**: 🔴 URGENT  
> **Status**: ✅ COMPLETE  
> **Created**: 2026-04-11  
> **Completed**: 2026-04-11  
> **Scope**: contextunity.shield (primary), contextunity.core (config helper)

---

## Problem Statement

Every administrative operation on Shield (changing project permissions, rotating HMAC, viewing policy) required `SHIELD_MASTER_KEY` in the CLI process environment. This created:

1. **Deployment coupling**: Project deploy scripts must store `SHIELD_MASTER_KEY` in their Ansible vault — a master secret that can decrypt the entire Shield database.
2. **systemd-creds incompatibility**: Once secrets are migrated to `systemd-cred`, CLI processes won't have access to `.env` at all.

---

## Solution: Project Admin Tokens

Introduced a **third trust tier** — a per-project admin credential that sits between the master key and the runtime HMAC:

| Tier | Credential | Can Do | Holder |
|------|-----------|--------|--------|
| **Master** | `SHIELD_MASTER_KEY` | Create/delete projects, rotate master key, encrypt DB | Shield daemon only (systemd-cred) |
| **Project Admin** | `admin_token` (per-project) | Set permissions, rotate HMAC, view policy for **scoped projects only** | Project deploy pipeline (Ansible vault) |
| **Runtime** | `CU_PROJECT_SECRET` (HMAC) | `IssueSessionToken`, runtime auth | Project backend (.env / systemd-cred of the project) |

## Implementation Summary

### Database Changes

Added `admin_token_hash` column to `project_keys` table (SHA-256 hash, never stores raw token).

### Admin Token Format

```
shield-admin:{project_id}:{random_32_bytes_b64}
```

### Project ID Constraints

Project IDs validated via `_validate_project_id()`: `[a-z0-9][a-z0-9_-]{0,62}`. No colons allowed (token delimiter safety).

### gRPC: `SyncProjectPolicy` RPC

Restored and refactored. Authenticates via `Bearer shield-admin:{project_id}:{secret}` header. Timing-safe comparison via `hmac.compare_digest`.

Supported actions:

| Action | Description |
|--------|-------------|
| `set_permissions` | Update project's allowed permissions list |
| `reset_hmac` | Generate new HMAC secret |
| `view_policy` | Read current policy |

### CLI Commands

| Command | Purpose |
|---------|---------|
| `contextshield project-create <id>` | Creates project + returns admin token |
| `contextshield admin-create <id>` | Generates new admin token (replaces old) |
| `contextshield admin-delete <id>` | Revokes admin token |
| `contextshield project-policy <id> --admin-token <token>` | Remote policy mgmt via gRPC |
| `contextshield project-policy <id> --permissions <perms>` | Local policy mgmt (needs SHIELD_MASTER_KEY) |

### Files Modified

| File | Change |
|------|--------|
| `shield/db/core.py` | `admin_token_hash` schema migration |
| `shield/db/pki.py` | Admin token gen in `create_project()`, `set_admin_token()`, `delete_admin_token()`, `_validate_project_id()` |
| `shield/db/models.py` | `admin_token_hash` field |
| `shield/service/handlers/pki.py` | Restored `sync_project_policy` with `_verify_admin_token()` |
| `shield/cli.py` | `admin-create`, `admin-delete`, `--admin-token` flag |
| `shield/admin.py` | `AdminClient` for remote gRPC policy management |
| `shield/.mise.toml` | Replaced `project-sync` with `admin-create`/`admin-delete` |
| `core/cli/validate.py` | Updated Shield policy hint |
| `core/config.py` | Added `_read_credential()` helper, exported in `__all__` |
| `shield/config.py` | `SHIELD_ENCRYPTION_KEY` via `_read_credential()` |
| `view/config/settings.py` | `SECRET_KEY` via `_read_credential()` |
| `infrastructure/ansible/roles/cu_service/tasks/deploy_one.yml` | Credential provisioning with `no_log` |
| `infrastructure/ansible/roles/cu_service/templates/service.j2` | `LoadCredentialEncrypted` directives |

---

## Related

- **systemd-creds & YAML config migration**: Extracted to `plans/_system/high_systemd_creds_and_yaml_config.md`
