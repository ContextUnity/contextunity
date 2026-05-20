# Shield Policy Management and Sync Runbook

This runbook describes how to manage and synchronize policies in `contextunity.shield` when modifying project permissions, tools, or manifests.

---

## ⚠️ Core Concept: Zero-Trust Policy Sync
**Changing a project's local `contextunity.project.yaml` manifest does NOT automatically elevate its permissions in the running system.**

Policies enforced by `contextunity.shield` are stored inside the Shield database (`shield.db`). These policies dictate what Session Tokens are issued to the project at runtime. The policy must be **explicitly synchronized** by an administrative process using the `SHIELD_MASTER_KEY`.

---

## How to Synchronize a Project Policy

If you modified the permissions or `tools` in a project's `contextunity.project.yaml`, you must push these changes to Shield's database.

### 1. Manual CLI Sync

You can update a project's allowed permissions directly using the `contextshield` CLI tool.

#### Option A: Local DB Mode (requires SHIELD_MASTER_KEY)
If running directly on the Shield host or with access to the Shield database file:
```bash
# 1. Provide the infrastructure master key
export SHIELD_MASTER_KEY=your_base64_master_key_here

# 2. Update permissions locally
uv run contextshield project-policy <project_id> --set brain:read,tools:write,memory:read
```

#### Option B: Remote Mode (requires Admin Token)
If modifying policy remotely over the gRPC service mesh without database access:
```bash
# 1. Point to the contextunity.shield gRPC service
export CU_SHIELD_GRPC_URL=localhost:50054

# 2. Update permissions remotely using an admin token
uv run contextshield project-policy <project_id> --set brain:read,tools:write,memory:read --admin-token <admin_token>
```

**Expected output:**
```
✅ Policy updated locally/remotely for '<project_id>':
   Max TTL:         3600 seconds
   Allowed:         brain:read, tools:write, memory:read
```

### 2. Syncing/Registering via Ansible
We use a dedicated ansible playbook (`register_tenant.yml`) executed on the `cu-shield` host itself where TLS certificates and database access are configured.

From the repository root, run:
```bash
ansible-playbook -i infrastructure/ansible/inventory.ini infrastructure/ansible/playbooks/register_tenant.yml
```
You will be prompted for the Tenant ID (Project ID) and the list of services (e.g. `brain,router`).


### 3. Applying the New Policy
After syncing the policy, the running application might still be using a cached Session Token.
**You must restart the project's application server (e.g., Django / FastAPI)** to abandon the cached token and request a fresh one from Shield.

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

## Troubleshooting Policies

### "Attenuation violation: requested permissions exceed parent scope"
- **Symptom**: The `contextunity.router` graph execution fails with an error that the requested tool permission exceeds the parent scope.
- **Cause**: The tool was not present in the project's policy in `shield.db` when the Session Token was minted.
- **Fix**: Run `sync-policy` for the project and **restart the project's web service**.

### "Shield: SyncProjectPolicy denied — invalid token"
- **Symptom**: The `sync-policy` command fails with a cryptographic verification error.
- **Cause**: The `SHIELD_MASTER_KEY` does not match the key that `contextunity.shield` was started with, or Shield is in an inconsistent PKI state.
- **Fix**: Verify `SHIELD_MASTER_KEY` matches the Shield environment configuration.

### "sqlite3.OperationalError: attempt to write a readonly database"
- **Symptom**: `sync-policy` fails on the Shield host.
- **Cause**: `shield.db` is owned by `root` but `contextunity.shield` runs as the `contextunity` user.
- **Fix**: Fix permissions:
  ```bash
  chown contextunity:contextunity /opt/contextunity.shield/data/shield.db
  chmod 660 /opt/contextunity.shield/data/shield.db
  ```
