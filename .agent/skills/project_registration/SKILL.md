---
name: project_registration
description: How project registration works in ContextUnity, including differences between Open-Source (HMAC) and Enterprise (Shield/Ed25519) modes.
---

# ContextUnity Project Registration Flow

The registration flow bridges the gap between an independent project application (e.g. Django) and the central ContextUnity infrastructure (`ContextRouter`, `ContextShield`).

When a project starts, it has a local `contextunity.project.yaml` manifest. The goal of registration is to securely notify the infrastructure about the project's identity, its allowed tools, and graph configurations.

There are two primary operation modes dictating how this flow works:

---

## 1. Open-Source Mode (HMAC-based)

In environments without `ContextShield`, projects rely on a shared symmetric key (`CU_PROJECT_SECRET`).

**Flow:**
1. **Bootstrap:** Project application calls `register_and_start` via the SDK.
2. **Key Loading:** SDK reads `CU_PROJECT_SECRET` from the environment.
3. **Registration:** SDK sends a gRPC `RegisterManifest` stream to `ContextRouter`.
4. **Authentication:** `ContextRouter` receives `x-context-token`, verifies it using the HMAC secret configured in its own environment, and registers the project's manifest in memory.
5. **Execution:** All subsequent requests (like LLM execution tasks) are signed via HMAC.

⚠️ **Limitations:** This mode lacks token attenuation, strict policy enforcement, and auditability.

---

## 2. Enterprise Mode (Shield / Ed25519)

When `ContextShield` is deployed, the system transitions to a zero-trust, capability-based security model using asymmetric cryptography (Ed25519). 

### Phase A: Administrative Policy Sync (The Pre-requisite)
Changing `contextunity.project.yaml` is not enough. The project's policy MUST be synchronized with `ContextShield`'s database by an administrator.

**How it works seamlessly via Ansible:**
We use a dedicated ansible playbook (`shield_register.yml`) executed on the `cu-shield` host itself where TLS certificates and `SHIELD_MASTER_KEY` are securely available.
From the project repository, you simply run:
```bash
./deploy.sh shield_register_project
```
Under the hood, this mints a transient administrative token and runs `uv run python -m contextcore.cli.admin sync-policy /path/manifest.yaml` via gRPC (over TLS) to `ContextShield`, storing the 15+ permissions natively.

### Phase B: Runtime Registration Flow
Once the policy is synced, the project can start safely:
1. **Initial Bootstrap:** Project SDK calls `register_and_start`.
2. **Session Minting:** Because `services.shield.enabled` is `true` in the manifest, the SDK makes a gRPC call to `ContextShield` to `IssueSessionToken`.
3. **Token Issuance:** `ContextShield` checks its database (populated in Phase A), signs an Ed25519 Session Token, and returns it to the project.
4. **Router Registration:** The SDK sends `RegisterManifest` to `ContextRouter` using the new Session Token in the `authorization` header.
5. **Transitive Trust:** `ContextRouter` extracts the Ed25519 token (kid format: `project:session-vN`). It recognizes Enterprise mode, fetches the public key from `ContextShield` (if not cached), and verifies the signature. 
   *(Note: The legacy `x-context-token` is still sent for identity enrichment, but the interceptors intelligently bypass HMAC warnings in Enterprise mode due to transitive trust).*
6. **Execution:** Nodes inside `ContextRouter` generate properly attenuated child tokens for individual tools before executing them via bidirectional streams.

---

## Common Debugging Scenarios

### "No HMAC secret found for project" (Warning log on Router)
If you see this warning during Enterprise startup, it means the `ContextRouter` interceptor incorrectly fell back into the HMAC path instead of honoring the Ed25519 session token. Check that `contextcore/security/interceptors.py` properly identifies the `kid` version as `session` and applies transitive trust to the identity token.

### "sqlite3.OperationalError: attempt to write a readonly database"
**Symptom:** `sync-policy` fails on the Shield host.
**Fix:** The `shield.db` file (and its directory) belongs to `root` but `ContextShield` runs as the `contextunity` user. Fix permissions:
`chown contextunity:contextunity /opt/contextshield/data/shield.db && chmod 660 /opt/contextshield/data/shield.db`

### "Delegation violation: requested permissions exceed parent scope"
**Symptom:** AI Analyst fails suddenly while trying to call a tool (e.g. `tool:medical_sql:execute`).
**Cause:** The policy inside Shield database is outdated. It lacks the newly appended tool from the project manifest.
**Fix:** Run `./deploy.sh shield_register_project` to update the permissions in Shield, then **restart the project web service** to flush its cached session token.
