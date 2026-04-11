---
title: Configuration
description: SharedConfig reference and environment variables for contextunity.core.
---

contextunity.core uses Pydantic `BaseModel` as the configuration contract. Values are loaded from environment variables via `load_shared_config_from_env()`.

## SharedConfig

```python
from contextunity.core.config import SharedConfig, load_shared_config_from_env

config = load_shared_config_from_env()
```

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LOG_LEVEL` | `INFO` | Logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `LOG_JSON` | `false` | Use JSON log format (`true`/`false`) |
| `REDIS_URL` | — | Redis connection URL (e.g., `redis://localhost:6379/0`) |
| `OTEL_ENABLED` | `false` | Enable OpenTelemetry tracing |
| `OTEL_ENDPOINT` | — | OpenTelemetry collector endpoint |
| `SERVICE_NAME` | — | Service name for observability |
| `SERVICE_VERSION` | — | Service version for observability |
| `TENANT_ID` | — | Default tenant ID for multi-tenant deployments |

### Security Environment Variables

Security is **always on** — no toggle needed. The signing backend is auto-detected from environment:

| Variable | Default | Description |
|----------|---------|-------------|
| `CU_PROJECT_SECRET` | — | HMAC secret for Open Source mode. Generate with `python -m contextunity.core.cli.mint hmac` |
| `CU_SHIELD_GRPC_URL` | — | Shield gRPC endpoint for Enterprise mode (alternative to `CU_PROJECT_SECRET`) |
| `REDIS_SECRET_KEY` | `false` | Encryption key for Redis-stored secrets. Set `false` to disable |

:::tip[Backend Auto-Detection]
- `CU_PROJECT_SECRET` set → `HmacBackend` (Open Source, stdlib only)
- `CU_SHIELD_GRPC_URL` set → `SessionTokenBackend` (Enterprise, Shield-signed)
- `set_signing_backend()` at bootstrap → `get_signing_backend()` everywhere (singleton)
:::

### SharedConfig Fields

```python
class SharedConfig(BaseModel):
    log_level: LogLevel                    # DEBUG, INFO, WARNING, ERROR, CRITICAL
    log_json: bool                         # JSON vs plain text logs
    redis_url: str | None                  # Redis connection
    otel_enabled: bool                     # OpenTelemetry tracing
    otel_endpoint: str | None              # OTEL collector endpoint
    service_name: str | None               # Service name for observability
    service_version: str | None            # Service version
    tenant_id: str | None                  # Default tenant ID
    security: SharedSecurityConfig         # Nested security config
```

:::note[Service-Specific Configuration]
`SharedConfig` contains only **common** settings. Service-specific variables like `BRAIN_DATABASE_URL`, `ROUTER_PORT`, and `TEMPORAL_HOST` are defined in each service's own configuration module:
- Brain → `contextunity.brain/config.py`
- Router → `contextunity.router/core/config/`
- Worker → `contextunity.worker/config.py`
:::

### Adding New Config Options

1. Add field to `SharedConfig` in `config.py`:
```python
class SharedConfig(BaseModel):
    my_new_option: str = Field(default="", description="My new option")
```

2. Add env loading in `load_shared_config_from_env()`:
```python
my_new_option=os.getenv("MY_NEW_OPTION", ""),
```

3. Document in README
4. Add tests

## Systemd Credentials (Production Hardening)

In production, secrets can be provisioned via `systemd-creds` instead of `.env` files. The `_read_credential()` helper in `contextunity.core.config` checks for systemd-managed credentials first, then falls back to environment variables:

```python
from contextunity.core.config import _read_credential

# Returns credential value from CREDENTIALS_DIRECTORY if available,
# otherwise returns the fallback (env var value)
secret = _read_credential("shield_master_key", os.getenv("SHIELD_MASTER_KEY", ""))
```

### How it works

1. **systemd sets `CREDENTIALS_DIRECTORY`** when `LoadCredentialEncrypted` is configured in the unit file
2. **`_read_credential(name)`** reads `$CREDENTIALS_DIRECTORY/{name}` if it exists
3. **Falls back to env var** (from `.env`) if no credential file is found

### Configuration priority

```
systemd-creds → .env → defaults
```

This is **optional** — `.env` files remain the default for development. No code changes needed in services that read through `SharedSecurityConfig`.

:::tip[Managed Secrets]
The following secrets are automatically handled via `_read_credential()`:
- `shield_master_key` — Shield PKI encryption
- `shield_encryption_key` — Shield compliance store
- `cu_project_secret` — HMAC signing
- `redis_secret_key` — Redis encryption
- `django_secret_key` — View (Django) session key
:::

