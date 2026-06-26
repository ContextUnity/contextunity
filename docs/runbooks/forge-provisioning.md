# ContextForge provisioning

Wire Forge to Brain with an **operator bearer** — Forge never mints tokens locally.

## Local development (recommended)

First-run bootstrap:

```bash
contextunity local init          # contextunity.yml + .env skeleton + local auth login
# or manually:
contextunity config init
contextunity local auth login    # needs CU_PROJECT_SECRET in CLI env — mints profile=local
contextunity local up            # Brain/Router/Worker + Forge on :8300
```

CLI reads bearer from `credentials.json` and sets `CU_FORGE_BOOTSTRAP_BEARER` on the Forge subprocess. For local HMAC verification it also passes `CU_PROJECT_SECRET` and `CU_LOCAL_MODE=1`; Forge still does not mint tokens.
Forge dashboard: `http://127.0.0.1:8300/`

## Standalone Forge (without `local up`)

```bash
contextunity local auth login
export CU_FORGE_BOOTSTRAP_BEARER="$(jq -r '.profiles.local.token' "${CU_CONFIG_DIR:-$HOME/.contextunity}/credentials.json")"
export CU_PROJECT_SECRET="${CU_PROJECT_SECRET:?set local HMAC secret}"
export CU_LOCAL_MODE=1
export CU_BRAIN_GRPC_URL="${CU_BRAIN_GRPC_URL:-localhost:50051}"
python -m contextunity.forge
```

See `services/forge/.env.example`.

## Production / Enterprise

1. Provision the `contextforge` Shield project once:

   ```bash
   uv run contextshield create-forge
   ```

2. Operators authenticate via Shield:

   ```bash
   contextunity auth login --profile remote
   ```

3. Pass the operator bearer to Forge (`CU_FORGE_BOOTSTRAP_BEARER`) or paste at `/login/`.

Forge does **not** read `credentials.json` and does **not** call `IssueSessionToken` itself — it forwards the operator bearer to Brain. `CU_PROJECT_SECRET` is required only for local HMAC bearer verification; remote/Shield sessions use Shield public-key verification instead.

Optional:

- `FORGE_SESSION_SECRET` — Starlette cookie signing (not operator auth; dev default built-in)
- `CU_FORGE_MCP_BEARER` — same bearer for MCP HTTP on port 8301

## Runtime identity

```text
CLI mint (local auth login)  →  credentials.json
local up / manual export     →  CU_FORGE_BOOTSTRAP_BEARER
local HMAC verification      →  CU_PROJECT_SECRET + CU_LOCAL_MODE=1
Forge middleware             →  session cookie OR env bearer
BrainAdminClient / MCP       →  same bearer in gRPC metadata
Brain interceptor            →  verifies signature + scopes
```

Implementation: `forge/auth/operator_bearer.py`, `forge/data/brain_admin_client.py`.

## Verification

```bash
uv run pytest services/forge/tests -q
uv run pytest services/shield/tests/test_cli_create_forge.py -q
```

## Related

- [Operator auth](../reference/operator-auth.md) — canonical contract
- [ContextForge consolidation plan (complete)](../../../planner/plans/complete/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md)
- [Security model](../architecture/security-model.md)
