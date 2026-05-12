---
title: Configuration
description: Config resolution architecture, precedence rules, and environment variables.
---

## Architecture

ContextUnity uses a **single config factory** (`load_service_config`) shared by all services and the CLI. The factory merges config files, `.env`, and environment variables with strict precedence rules.

### Precedence (highest wins)

```
ENV vars (shell)         ← always wins
└── .env file (CWD)     ← load_dotenv(override=False)
    └── service.yml      ← service-specific config
        └── contextunity.yml  ← platform defaults (CLI only)
            └── class defaults   ← Pydantic model
```

### Config File Resolution

When `load_service_config` looks for `{service}.yml`:

```
1. CU_{SERVICE}_CONFIG_FILE    ← explicit file path (highest)
2. CU_CONFIG_DIR/{service}.yml ← explicit directory
3. fallback_dirs/{service}.yml ← CWD for services, CLI dirs for CLI
4. /etc/contextunity/{service}.yml  ← Ansible production
```

`CU_CONFIG_DIR` overrides `fallback_dirs` when set. `.env` is always loaded from CWD regardless of config directory.

## Two Execution Contexts

### Service (standalone)

Services run independently from their own directory. Config is local:

```bash
# From services/brain/
uv run contextbrain serve
```

Resolution: `ENV > .env (CWD) > brain.yml (CWD) > /etc/contextunity/brain.yml > defaults`

The service has **no knowledge** of `contextunity.yml` — that file belongs exclusively to the CLI.

### CLI

The CLI reads `contextunity.yml` (platform config) via its own fallback chain:

```bash
contextunity up
contextunity brain status
```

Resolution for CLI config: `ENV > .env > contextunity.yml`

CLI helpers:
- `contextunity config init` creates a baseline `contextunity.yml` and `.env`
- `contextunity config init --yes` overwrites existing files non-interactively
- `contextunity config show` prints resolved config and external probe status (masked by default)
- `contextunity config show --show-secrets` reveals full security values for local debugging

CLI searches for `contextunity.yml` in:
1. `CU_CONFIG_DIR/` (if set)
2. `CWD/.contextunity/` → `~/.contextunity/` (fallback)
3. `/etc/contextunity/` (system)

Both contexts can run simultaneously without conflicts — they read different config sources.

### External Services from CLI Config

`contextunity.yml` may define optional external integrations:

```yaml
shield:
  enabled: false
  url: localhost:50054

zero:
  enabled: false
  url: localhost:50053
```

When configured, CLI forwards:
- `CU_SHIELD_GRPC_URL`
- `CU_ZERO_GRPC_URL`

to local Router/Brain/Worker runtime env, and prints startup/status reachability probes.

### CI / Production

Set `CU_CONFIG_DIR=/etc/contextunity` — both CLI and services find their configs in one place:
- CLI → `/etc/contextunity/contextunity.yml`
- Brain → `/etc/contextunity/brain.yml`
- Router → `/etc/contextunity/router.yml`

## SharedConfig

```python
from contextunity.core.config import get_core_config

config = get_core_config()
```

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LOG_LEVEL` | `INFO` | Logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `LOG_JSON` | `false` | Use JSON log format |
| `REDIS_ENABLED` | `true` | Enable Redis for service mesh and caching |
| `REDIS_URL` | — | Redis connection URL (e.g., `redis://localhost:6379/0`) |
| `SERVICE_NAME` | — | Service name for observability |
| `SERVICE_VERSION` | — | Service version for observability |
| `CU_LOCAL_MODE` | `false` | Local mode — embedded SQLite, Huey task runner |
| `CU_BRAIN_MODE` | `grpc` | Brain mode: `grpc` (remote) or `local` (SQLite) |
| `CU_CONFIG_DIR` | CWD | Override config file search directory |

### Security Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `CU_PROJECT_SECRET` | — | HMAC secret for Open Source mode |
| `CU_SHIELD_GRPC_URL` | — | Shield gRPC endpoint for Enterprise mode |
| `REDIS_SECRET_KEY` | `false` | Encryption key for Redis-stored secrets |
| `SHIELD_MASTER_KEY` | — | Shield PKI master key |

:::tip[Backend Auto-Detection]
- `CU_PROJECT_SECRET` set → `HmacBackend` (Open Source, stdlib only)
- `CU_SHIELD_GRPC_URL` set → `SessionTokenBackend` (Enterprise, Shield-signed)
:::

### Config File Override Variables

| Variable | Scope | Description |
|----------|-------|-------------|
| `CU_CONFIG_DIR` | All | Directory for `{service}.yml` files. Overrides CWD and fallback dirs |
| `CU_BRAIN_CONFIG_FILE` | Brain | Explicit path to brain config file |
| `CU_ROUTER_CONFIG_FILE` | Router | Explicit path to router config file |
| `CU_CONTEXTUNITY_CONFIG_FILE` | CLI | Explicit path to `contextunity.yml` |
| `CU_{SERVICE}_CONFIG_FILE` | Any | Pattern: uppercase service name |

### Adding New Config Options

1. Add field to `SharedConfig` in `models.py`:
```python
class SharedConfig(BaseModel):
    my_new_option: str = Field(default="", description="My new option")
```

2. Add env mapping in `_shared_env_kwargs()` inside `factory.py`:
```python
"MY_NEW_OPTION": "my_new_option",
```

3. Document in this page
4. Add tests

## Systemd Credentials (Production)

In production, secrets can be provisioned via `systemd-creds` instead of `.env` files:

```python
from contextunity.core.config import _read_credential

secret = _read_credential("shield_master_key", os.getenv("SHIELD_MASTER_KEY", ""))
```

### Priority

```
systemd-creds → ENV vars → .env → defaults
```

:::tip[Managed Secrets]
The following secrets are automatically handled via `_read_credential()`:
- `shield_master_key` — Shield PKI encryption
- `shield_encryption_key` — Shield compliance store
- `cu_project_secret` — HMAC signing
- `redis_secret_key` — Redis encryption
- `django_secret_key` — View (Django) session key
:::
