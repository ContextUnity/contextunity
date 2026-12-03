---
title: "Shield Policy Management and Sync Runbook"
doc_type: guide
---

# Shield Policy Management and Sync Runbook

This runbook describes how to manage and synchronize policies in `contextunity.shield` when modifying project permissions, tools, or manifests.

---

## ⚠️ Core Concept: Zero-Trust Policy Sync
**Permission changes take effect after an administrator synchronizes Shield policy.**

Policies enforced by `contextunity.shield` are stored inside the Shield database (`shield.db`). These policies dictate what Session Tokens are issued to the project at runtime. The policy must be **explicitly synchronized** by an administrative process using the `SHIELD_MASTER_KEY`.

---

## How to Synchronize a Project Policy

If you modified the permissions or `tools` in a project's `contextunity.project.yaml`, you must push these changes to Shield's database.

### 1. Manual CLI Sync

You can update a project's allowed permissions directly using the `contextshield` CLI tool.

#### Option A: Local DB Mode (requires SHIELD_MASTER_KEY)
Run on the Shield host or with access to the Shield database file. This
platform-operator path is the only one that can widen a project's permission
(`--set`, `--allow`) or tenant (`--tenants`) ceiling:
```bash
# 1. Provide the infrastructure master key
export SHIELD_MASTER_KEY=your_base64_master_key_here

# 2. Update permissions locally
uv run contextshield project-policy <project_id> --set brain:read,tools:write,memory:read
```

#### Option B: Remote Mode (requires Admin Token, narrow only)
Remote mode sends `SyncProjectPolicy` over gRPC with the project admin token.
That token is attenuation-only: `--set` and `--tenants` may keep or remove
entries from the stored ceiling, and Shield returns `forbidden` (CLI exit code
`1`) for any added permission or tenant. Use Option A to widen.
```bash
# 1. Point to the contextunity.shield gRPC service
export CU_SHIELD_GRPC_URL=localhost:50054

# 2. Narrow permissions remotely using an admin token
uv run contextshield project-policy <project_id> --set brain:read,memory:read --admin-token <admin_token>
```

**Expected output:**
```
✅ Policy updated locally/remotely for '<project_id>':
   Max TTL:         3600 seconds
   Allowed:         brain:read, tools:write, memory:read
```

### 2. Syncing/Registering via Ansible
We use a dedicated ansible playbook (`register_tenant.yml`) executed on the `cu-shield` host itself where TLS certificates and database access are configured.

From the repository root, create a controller-owned private directory and pass
an unused absolute output path for the generated registration record:
```bash
install -d -m 0700 "$HOME/.contextunity/registrations"
ansible-playbook -i infrastructure/ansible/inventory/hosts.yml \
  infrastructure/ansible/playbooks/register_tenant.yml \
  -e "registration_output_path=$HOME/.contextunity/registrations/<project-id>.json"
```
The playbook prompts for the Tenant ID (Project ID), services (for example,
`brain,router`), and bootstrap secret. It rejects an existing output file or
a directory that is not owned by the controller user with mode `0700`.


### 3. Applying the New Policy
After syncing the policy, the running application might still be using a cached Session Token.
Request a fresh Shield session token after the policy change. Restart an
application server when its bootstrap layer retains the old session token.

---

## Project Registration Flow

The registration flow bridges the gap between an independent project application (e.g., Django) and the central ContextUnity infrastructure.

```
┌─────────────────┐             ┌──────────────────┐             ┌────────────────┐
│   Project SDK   │             │   Router Service │             │ Shield Service │
└────────┬────────┘             └────────┬─────────┘             └────────┬───────┘
         │                               │                                │
         │  1. IssueSessionToken         │                                │
         ├───────────────────────────────┼───────────────────────────────>│
         │  2. Return Signed SessionToken│                                │
         |<──────────────────────────────┼────────────────────────────────┤
         │                               │                                │
         │  3. RegisterManifest(Token)   │                                │
         ├──────────────────────────────>│                                │
         │                               │  4. Verify Token (Ed25519)     │
         │                               ├───────────────────────────────>│
         │                               │  5. Transitive Trust Approved  │
         │                               |<───────────────────────────────┤
         │                               │                                │
```

---

## Incident: Revoking a Compromised Session Token

**A leaked session token is not fully contained by revoking the token alone.**
The project's HMAC bootstrap secret can mint a *new* session token at any time —
revoking only the leaked token leaves the minter in the attacker's hands. Always
do **both** steps below.

Both `--revoke-token` and `--revoke-all` are Redis-backed and therefore only
available remotely (`--admin-token`), not against the local DB.

### 1. Denylist the specific token (if you have its `revocation_id`)

`IssueSessionToken` returns a `revocation_id` alongside the `session_token`
(distinct from the token's `token_id`). If you captured it at issuance time:

```bash
uv run contextshield project-policy <project_id> \
  --admin-token <admin_token> \
  --revoke-token "session:<project_id>:<opaque-suffix>"
```

This adds the id to the Redis denylist; the interceptor rejects it fail-closed
on the next request, self-expiring with the token's remaining TTL (override
with `--revoke-token-ttl <seconds>` if it should outlive the server default).

### 2. If you do NOT have the `revocation_id` (or must assume multiple leaked tokens)

Bump the project's revoke-all epoch. This invalidates **every** outstanding
session token for the project in O(1) — no enumeration, no key rotation:

```bash
uv run contextshield project-policy <project_id> \
  --admin-token <admin_token> \
  --revoke-all
```

Any session token whose issue time predates the bump is rejected on next use.
New tokens issued after the bump are unaffected.

### 3. Always also rotate the HMAC bootstrap secret

Neither step above stops the attacker from minting a **new** session token if
they still hold the project's bootstrap HMAC secret. Rotate it in the same
incident — remotely, with the same admin token used above (no local
`SHIELD_MASTER_KEY` access required):

```bash
uv run contextshield project-reset-hmac <project_id> --admin-token <admin_token>
```

(If you do have local DB access instead, omit `--admin-token` to reset against
the local `shield.db` directly.)

Any service instance relying on the old HMAC secret for bootstrap auth must be
updated with the new one (it is returned in the response — treat it as a
secret, do not log it).

> **Rule of thumb:** revoke (token or all) **+** `reset_hmac`, together. Doing
> only one leaves an active path back in for the attacker.

---

## Troubleshooting Policies

### "Attenuation violation: requested permissions exceed parent scope"
- **Symptom**: The `contextunity.router` graph execution fails with an error that the requested tool permission exceeds the parent scope.
- **Cause**: The tool was not present in the project's policy in `shield.db` when the Session Token was minted.
- **Fix**: Run `contextshield project-policy` for the project in local DB mode
  (Option A; adding a permission is a widening) and obtain a fresh session token
  (restart the application if it retains the old token).

### "Project admin token may only preserve or narrow ..."
- **Symptom**: `contextshield project-policy ... --admin-token` exits with `forbidden`.
- **Cause**: The request adds a permission or tenant to the stored ceiling; project admin tokens are attenuation-only.
- **Fix**: Run the same `--set`/`--tenants` change without `--admin-token` on the Shield host (Option A).

### "Shield: SyncProjectPolicy denied — invalid token"
- **Symptom**: `contextshield project-policy` fails with a cryptographic verification error.
- **Cause**: The `SHIELD_MASTER_KEY` does not match the key that `contextunity.shield` was started with, or Shield is in an inconsistent PKI state.
- **Fix**: Verify `SHIELD_MASTER_KEY` matches the Shield environment configuration.

### "sqlite3.OperationalError: attempt to write a readonly database"
- **Symptom**: `contextshield project-policy` fails on the Shield host.
- **Cause**: `shield.db` is owned by `root` but `contextunity.shield` runs as the `contextunity` user.
- **Fix**: Fix permissions:
  ```bash
  chown contextunity:contextunity /opt/contextunity.shield/data/shield.db
  chmod 660 /opt/contextunity.shield/data/shield.db
  ```
