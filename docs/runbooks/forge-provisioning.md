# ContextForge provisioning

Register the **`contextforge`** Shield project and wire Forge runtime identity.

## One-time operator steps

### 1. Create project in Shield

From the Shield service directory (or any cwd with `SHIELD_MASTER_KEY` / `SHIELD_DB_PATH`):

```bash
uv run contextshield create-forge
```

Output includes:

| Field | Env / file |
|---|---|
| HMAC Secret | `CU_PROJECT_SECRET` in `forge.yaml` or service `.env` |
| Admin Token | Ansible vault (remote `SyncProjectPolicy` only) |
| kid | informational |

`create-view` is **deprecated** and delegates to `create-forge`.

### 2. Configure Forge service

Copy `services/forge/forge.yaml.example` → `/etc/contextunity/forge.yaml` (or project-local).

Required:

- `security.project_secret` / `CU_PROJECT_SECRET`
- `shield_url` / `CU_SHIELD_GRPC_URL` (Enterprise — Forge session uses `IssueSessionToken`)

Recommended for browser access:

- `CU_PROJECT_SECRET` — shared HMAC secret (Open Source path; same as other CU services)
- `FORGE_DASHBOARD_PASSWORD` — optional shared password for `/login/`
- `FORGE_SESSION_SECRET` — optional cookie signing secret

`contextunity local up` mints `CU_FORGE_BOOTSTRAP_BEARER` for Forge when `CU_PROJECT_SECRET` is set.
Setting `CU_LOCAL_MODE=1` alone does **not** disable dashboard auth.

### 3. Runtime identity (no local mint)

Forge loads **`ForgeSession`** (`forge/auth/session.py`):

1. HMAC bootstrap with `CU_PROJECT_SECRET`
2. `IssueSessionToken` from Shield with attenuated permissions
3. Brain / Admin clients consume cached session tokens — **not** `mint_service_token`

```python
from contextunity.forge.auth.session import get_forge_session

session = get_forge_session()
await session.startup()
token = session.get_brain_token()
```

## Verification

```bash
uv run pytest services/shield/tests/test_cli_create_forge.py -q
uv run pytest services/forge/tests -q
```

## Related

- [ContextForge consolidation plan](../../planner/plans/active/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md) — WS-7a
- [Security model](../architecture/security-model.md)
