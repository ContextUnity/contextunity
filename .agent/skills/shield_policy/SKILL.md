---
name: shield_policy
description: How to manage, synchronize, and debug ContextShield project policies, including permissions, token attenuation, and the SyncProjectPolicy CLI tool.
---

# ContextShield Policy Management

## When to Use This Skill

- You changed `contextunity.project.yaml` but the new permissions or tools are returning `PERMISSION_DENIED` or `Attenuation violation`.
- You need to register a new project's capabilities in the ContextUnity ecosystem.
- You are debugging token mismatches between what the project requests and what the Router allows.

---

## ⚠️ Core Concept: Zero-Trust Policy Sync

**Changing the `contextunity.project.yaml` manifest does NOT automatically update the project's permissions in the running system.**

By design in our Zero-Trust architecture, a project application (e.g., the Django backend) **cannot** unilaterally elevate its own privileges by altering its manifest and sending it to Shield. The policies enforced by `ContextShield` live inside `shield.db` and dictate what Session Tokens are issued to the project.

The policy must be **explicitly synchronized** by a top-level administrative process (like Ansible, a CI pipeline, or an administrator) using the `SHIELD_MASTER_KEY`.

---

## How to Synchronize a Project Policy

If you modified the permissions or `tools` in a project's `contextunity.project.yaml`, you must push these changes to Shield's database.

```bash
# 1. Point to the ContextShield gRPC service
export CONTEXTSHIELD_GRPC_URL=localhost:50054

# 2. Provide the infrastructure master key (allows admin token minting)
export SHIELD_MASTER_KEY=your_base64_master_key_here

# 3. Run the synchronization command using contextcore admin CLI
uv run --package contextcore python -m contextcore.cli.admin sync-policy /path/to/project/contextunity.project.yaml
```

**Expected output:**
```
🔄 Syncing policy for 'contextmed' via gRPC to localhost:50054...
✅ Policy updated for 'contextmed'
```

### Applying the New Policy

After successfully syncing the policy, the running application might still be using a cached Session Token with the old permissions. 
**You must restart the project's application server (e.g., Django / FastAPI)** so that it abandons its cached session token and requests a fresh one from Shield.

---

## Troubleshooting

### "Attenuation violation: requested permissions exceed parent scope"
**Symptom:** The `ContextRouter` graph execution fails with an error that `['tool:my_new_tool']` exceeds the parent scope.
**Cause:** 
1. The tool `my_new_tool` was not present in the project's policy in `shield.db` when the Session Token was minted.
2. The `ContextRouter`'s `TokenBuilder` tries to strip privileges down for a specific node execution but notices the project's master token doesn't even possess the requested privilege.
**Fix:** Run `sync-policy` for the project and **restart the project's web service**.

### "Shield: SyncProjectPolicy denied — invalid token"
**Symptom:** The `sync-policy` command fails with a cryptographic verification error.
**Cause:** The `SHIELD_MASTER_KEY` provided in the environment variable does not match the key that `ContextShield` was started with, or `ContextShield` was started without the master key and is in an inconsistent PKI state.
**Fix:** Verify `SHIELD_MASTER_KEY` matches the `.env.services` or `services/contextshield/.env` configuration, and ensure Shield was started successfully.

### "gRPC connection failed: StatusCode.UNAVAILABLE"
**Symptom:** The Sync CLI cannot reach Shield.
**Cause:** Shield is not running or `CONTEXTSHIELD_GRPC_URL` is configured incorrectly.
**Fix:** Ensure Shield is running (e.g., via `./infrastructure/scripts/start_contextunity_services.sh shield` or `uv run python -m contextshield`) and the port matches the environment variable.

---

## Token Attenuation Internals

Tokens start with broad policies (e.g., `tool:*`) and are systematically stripped down to specific execution scopes (e.g., `tool:medical_sql`) just before a LangGraph node executes an LLM call.

- **Storage:** Shield parses the tool names from `contextunity.project.yaml` (stripping execution suffixes like `:execute`) and stores the base string in `shield.db`.
- **Validation:** When `ContextRouter` wraps a graph node, it takes the project's broad Token and attempts to build an "Execution Token". If the exact requested capability (or a wildcard prefix like `tool:*`) exists in the broad Token, the Execution Token is successfully minted with the reduced scope.
