# Operator authentication

This document is the canonical contract for ContextUnity **operator credentials** —
how local and remote CLI/Forge/MCP clients authenticate against Brain admin RPCs.

## Overview

| Path | Command | Token source | Production-safe |
|------|---------|--------------|-----------------|
| **Local dev** | `contextunity local auth login` | HMAC mint (`CU_PROJECT_SECRET`) | No — local stack only |
| **Local scoped** | `contextunity local auth login --tenant demo` | HMAC mint, tenant-scoped | No — dev/user-like |
| **Remote ops** | `contextunity auth login` | Shield `IssueSessionToken` | Yes |
| **Bootstrap** | `contextunity local init` | Config + `local auth login` | No — first-run helper |

Production Brain/Forge never auto-mints operator tokens. **Local bootstrap** is operator-driven:
`local auth login` (CLI mints into `credentials.json`) → `local up` (CLI passes bearer to Forge).

`CU_LOCAL_MODE=1` is set by the CLI supervisor for local-stack wiring. Forge does not treat it as a login bypass; it only allows a presented CLI bearer to be verified with the local HMAC secret.

## Credential file

**Path resolution** (all components share `contextunity.core.config.paths`):

1. `CU_OPERATOR_CREDENTIALS` — explicit file path
2. `{CU_CONFIG_DIR}/credentials.json` — default
3. `CU_CONFIG_DIR` follows the same discovery chain as YAML config:
   `CU_CONFIG_DIR` env → `CWD/.contextunity` → `~/.contextunity`

**Permissions:** directory `0700`, file `0600`.

### Schema (version 1)

```json
{
  "version": 1,
  "profiles": {
    "local": {
      "token": "<bearer>",
      "kind": "local-platform-admin",
      "target": "local",
      "project_id": "contextunity",
      "brain_url": "localhost:50051",
      "exp_unix": 1710000000.0,
      "minted_at": "2026-06-12T12:00:00Z"
    },
    "tenant-demo": {
      "token": "<bearer>",
      "kind": "local-scoped",
      "target": "local",
      "project_id": "contextunity",
      "brain_url": "localhost:50051",
      "allowed_tenants": ["demo"],
      "exp_unix": 1710000000.0,
      "minted_at": "2026-06-12T12:00:00Z"
    },
    "remote": {
      "token": "<shield-session>",
      "kind": "shield-session",
      "target": "remote",
      "project_id": "contextunity",
      "brain_url": "brain.prod.example:50051",
      "exp_unix": 1710000000.0,
      "minted_at": "2026-06-12T12:00:00Z"
    }
  }
}
```

### Profile kinds

| `kind` | Minted by | Permissions | TTL default |
|--------|-----------|-------------|-------------|
| `local-platform-admin` | `local auth login` (no `--tenant`) | `admin:all` + read bundle | **24h** |
| `local-scoped` | `local auth login --tenant …` | `admin:read` + read bundle, `allowed_tenants` set | **7d** |
| `shield-session` | `auth login` | Shield-attenuated `admin:read` | Shield session TTL |

Legacy kinds (`hmac-local-platform`, `hmac-local-scoped`, `hmac-local`) are still
accepted for read/bootstrap but new logins write the explicit names above.

### Audience fields

| Field | Purpose |
|-------|---------|
| `target` | `local` or `remote` — prevents cross-context token reuse |
| `project_id` | HMAC/Shield project the token belongs to |
| `brain_url` | Brain gRPC endpoint the profile was minted for |
| `allowed_tenants` | Stored scope hint (scoped local profiles) |

## Environment variables

| Variable | Default | Role |
|----------|---------|------|
| `CU_CONFIG_DIR` | `CWD/.contextunity` → `~/.contextunity` | Config + credentials directory |
| `CU_OPERATOR_CREDENTIALS` | `{CU_CONFIG_DIR}/credentials.json` | Explicit credentials file |
| `CU_OPERATOR_PROFILE` / `CU_PROFILE` | `local` | Active profile name |
| `CU_PROJECT_SECRET` | — | Required for local HMAC mint and local Forge verification |
| `CU_TOKEN` | — | Ephemeral override (skips file lookup) |
| `CU_FORGE_BOOTSTRAP_BEARER` | — | Operator bearer for Forge HTTP (CLI sets on `local up`) |
| `CU_FORGE_MCP_BEARER` | — | Same bearer for Forge MCP HTTP subprocess |

## Commands

### Developer bootstrap (local mode)

```bash
contextunity local init      # config skeleton + local auth login (profile=local)
contextunity local auth login   # if init skipped — mint profile=local (needs CU_PROJECT_SECRET in CLI env)
contextunity local up        # Brain/Router/Worker + Forge; requires active local credentials
```

**What `local up` does for Forge:**

1. `ensure_local_operator_credentials()` — fail closed without profile `local` (or `CU_TOKEN` override)
2. CLI reads bearer from `credentials.json` (profile `local`)
3. CLI spawns Forge with `CU_FORGE_BOOTSTRAP_BEARER`, `CU_FORGE_MCP_BEARER`, `CU_PROJECT_SECRET`, and `CU_LOCAL_MODE=1`
4. Forge seeds browser session from env bearer (`forge/auth/bootstrap.py`) — no file read, no mint

`CU_PROJECT_SECRET` is passed to the local Forge subprocess only to verify the CLI-minted HMAC bearer. It is not used to mint tokens and must not be used for remote/production Forge auth.

`local up` fails closed when no active local profile exists:

```
Local operator credentials not found.

Run:
  contextunity local auth login
```

Overrides: `CU_TOKEN`, `CU_FORGE_BOOTSTRAP_BEARER`.

### Local operator API (power users / tests)

```bash
contextunity local auth login                    # profile=local, admin:all, 24h TTL
contextunity local auth login --tenant demo        # profile=local by default, scoped
contextunity local auth login --profile tenant-demo -t demo
contextunity local auth status [--profile local] [--json]
contextunity local auth profiles
contextunity local auth logout [--profile local]
```

`local auth status` reports: **kind**, **project**, **target**, **brain_url**,
**tenants**, **permissions**, **expires** (human-readable + unix).

### Remote operator API

```bash
contextunity auth login [--profile remote] [--url shield:port]
contextunity auth status [--profile remote] [--json]
contextunity auth logout [--profile remote]
```

Remote login stores `target=remote` and never treats local-mint tokens as production
credentials. `CLIClient` rejects `local-*` profiles when the resolved Brain URL is
non-loopback.

## Token resolution order (`CLIClient`)

1. Explicit `--token` / constructor override
2. `CU_TOKEN` env
3. `{CU_OPERATOR_PROFILE}` entry from credentials file (with audience validation)
4. Fail closed with configuration error

## Forge standalone

Forge does **not** read `credentials.json` or mint tokens. In local HMAC mode it requires `CU_PROJECT_SECRET` to verify the presented CLI bearer; remote Shield sessions do not use this secret.

| Variable | Role |
|----------|------|
| `CU_FORGE_BOOTSTRAP_BEARER` | Operator bearer (CLI `local up` sets this automatically) |
| `CU_PROJECT_SECRET` | Local HMAC verifier secret for the presented bearer |
| `CU_LOCAL_MODE` | Enables local HMAC verification path; not a login bypass |
| `CU_BRAIN_GRPC_URL` | Brain gRPC target (default `localhost:50051`) |
| `CU_FORGE_MCP_BEARER` | Same bearer for MCP HTTP subprocess |

Standalone example — see `services/forge/.env.example`:

```bash
contextunity local auth login
export CU_FORGE_BOOTSTRAP_BEARER="$(jq -r '.profiles.local.token' ~/.contextunity/credentials.json)"
export CU_PROJECT_SECRET="${CU_PROJECT_SECRET:?set local HMAC secret}"
export CU_LOCAL_MODE=1
export CU_BRAIN_GRPC_URL=localhost:50051
python -m contextunity.forge
```

**Removed from Forge:** password login, credentials file read, local-mode auth gates, server-side HMAC mint.

**Session cookies:** Starlette needs an internal signing key for the browser session cookie (not operator auth). Default dev key is built-in; optional `FORGE_SESSION_SECRET` only for production cookie signing.

`CU_LOCAL_MODE` does not authenticate by itself. Forge only uses it to select the local HMAC verifier for an already presented bearer.

## Permission model

Cross-tenant Brain admin RPCs require explicit `admin:all` in the token.
Empty `allowed_tenants` does **not** mean all tenants.

| Scenario | Permissions | Tenants |
|----------|-------------|---------|
| Local platform operator | `admin:all` | none (all tenants via permission) |
| Local project dev | `admin:read` | explicit `--tenant` list |
| Remote Shield session | `admin:read` (attenuated) | project policy |

Brain `_require_admin_tenant_scope`: `admin:all` + omitted RPC tenant → all tenants;
`admin:read` requires tenant on RPC unless exactly one allowed tenant.

## Security invariants

1. Local `admin:all` mint is **never** a production auth path.
2. Credentials file is operator-local state, not checked into git.
3. Forge never reads `credentials.json` — CLI passes bearer via env on `local up`.
4. CLI validates `brain_url` / `target` before using a stored profile remotely.
5. TTL is explicit: 24h platform admin, 7d scoped local, Shield TTL for remote.

## Related docs

- [CLI architecture](../architecture/cli-architecture.md)
- [Security model](../architecture/security-model.md)
- [Core configuration](https://github.com/contextunity/contextunity/blob/main/website/src/content/docs/core/configuration.md)

## Implementation map

| Module | Responsibility |
|--------|----------------|
| `contextunity.core.config.paths` | `CU_CONFIG_DIR`, credentials path, profile env |
| `contextunity.core.operator_credentials` | File I/O, kinds, audience helpers |
| `contextunity.core.operator_auth` | Local HMAC mint + TTL constants |
| `contextunity.cli.commands.local_auth` | `local auth *` commands |
| `contextunity.cli.commands.auth` | Remote Shield login |
| `contextunity.cli.local.credentials_gate` | `local up` fail-closed gate |
| `contextunity.cli.operator_policy` | CLI audience validation |
| `contextunity.cli.local.forge` | Forge subprocess env + lifecycle (`local up`) |
| `contextunity.forge.auth.bootstrap` | `CU_FORGE_BOOTSTRAP_BEARER` → HTTP session cookie |
