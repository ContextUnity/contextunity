# Systemd-Creds & YAML Service Configuration

> **Priority**: 🟡 HIGH  
> **Status**: 📋 PLANNED (Phase 1 complete)  
> **Created**: 2026-04-11  
> **Scope**: All services (contextunity.core, contextunity.shield, contextunity.router, contextunity.worker, contextunity.view)  
> **Extracted from**: `plans/shield/done/create_project_admin_shield.md` (Part 2)

---

## Problem Statement

ContextUnity services currently store **all** configuration in flat `.env` files. This creates several issues:

1. **Secrets in plaintext**: API keys, encryption keys, and HMAC secrets sit unencrypted on disk in `.env` files.
2. **No structure**: `.env` files don't support nesting, categories, or comments — leading to long, flat lists that are hard to audit.
3. **No type safety**: Everything is a string. Booleans, integers, and lists require ad-hoc parsing.
4. **DevOps friction**: Operators must manually map between Ansible variables, `.env` templates, and Python config classes.

## Solution: 3-Tier Configuration Architecture

```
┌─────────────────────────────────────────────┐
│  Tier 1: systemd-creds (encrypted on disk)  │
│  Only actual secrets. Read via              │
│  _read_credential() from contextunity.core.           │
│                                             │
│  • SHIELD_MASTER_KEY                        │
│  • SHIELD_ENCRYPTION_KEY                    │
│  • CU_PROJECT_SECRET                        │
│  • REDIS_SECRET_KEY                         │
│  • DJANGO_SECRET_KEY (View)                 │
│  • LANGFUSE_SECRET_KEY (Router)             │
│  • ADMIN_TOKEN (per-project)                │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 2: /etc/contextunity/<svc>.yml        │
│  Structured config. Loaded by               │
│  _read_service_config() from contextunity.core.       │
│                                             │
│  • gRPC endpoints and ports                 │
│  • Service URLs (Brain, Router, Worker)     │
│  • Log level and format                     │
│  • TLS settings                             │
│  • Service-specific non-secret config       │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 3: .env (development fallback)        │
│  Default for local dev. No changes needed   │
│  for existing workflows. Overridden by      │
│  Tier 1 and Tier 2 when present.            │
└─────────────────────────────────────────────┘
```

**Priority order**: systemd-creds > YAML > .env > defaults

---

## Part 1: systemd-creds (✅ COMPLETE)

### What was done

1. **`_read_credential()`** added to `contextunity.core.config` — reads from `CREDENTIALS_DIRECTORY` (set by systemd), falls back to env var.
2. **Secrets wired through `_read_credential()`**:
   - `SHIELD_MASTER_KEY` — via `SharedSecurityConfig`
   - `SHIELD_ENCRYPTION_KEY` — via `shield/config.py`
   - `CU_PROJECT_SECRET` — via `SharedSecurityConfig`
   - `REDIS_SECRET_KEY` — via `SharedSecurityConfig`
   - `DJANGO_SECRET_KEY` — via `view/config/settings.py`
3. **Ansible infrastructure**:
   - `deploy_one.yml` — provisions encrypted credentials to `/etc/credstore.encrypted/`
   - `service.j2` — `LoadCredentialEncrypted` directives from `svc_cfg.credentials`
   - `no_log: true` on credential provisioning tasks
4. **Security hardening**:
   - `/etc/credstore.encrypted/` has `0700` permissions
   - Credentials are named `{svc}_{credential_name}` to avoid collisions

### Secret inventory

| Service | Credential Name | Source Env Var |
|---------|----------------|----------------|
| Shield | `shield_master_key` | `SHIELD_MASTER_KEY` |
| Shield | `shield_encryption_key` | `SHIELD_ENCRYPTION_KEY` |
| Router | `cu_project_secret` | `CU_PROJECT_SECRET` |
| Router | `redis_secret_key` | `REDIS_SECRET_KEY` |
| Worker | `redis_secret_key` | `REDIS_SECRET_KEY` |
| View | `django_secret_key` | `SECRET_KEY` |
| View | `cu_project_secret` | `CU_PROJECT_SECRET` |
| View | `redis_secret_key` | `REDIS_SECRET_KEY` |

### Ansible configuration example

```yaml
# In group_vars or host_vars:
cu_services:
  shield:
    credentials:
      - { name: shield_master_key, value: "{{ vault_shield_master_key }}" }
      - { name: shield_encryption_key, value: "{{ vault_shield_encryption_key }}" }
  router:
    credentials:
      - { name: cu_project_secret, value: "{{ vault_cu_project_secret }}" }
      - { name: redis_secret_key, value: "{{ vault_redis_secret_key }}" }
```

---

## Part 2: YAML Service Configuration (📋 PLANNED)

### 2.1 Config file location

```
/etc/contextunity/
├── shield.yml
├── router.yml
├── worker.yml
├── view.yml
├── brain.yml
└── zero.yml          # (future)
```

For development: `~/.config/contextunity/<svc>.yml` or `services/<svc>/config.yml`.

### 2.2 YAML schema (per service)

#### Shield (`/etc/contextunity/shield.yml`)

```yaml
service:
  name: contextshield
  version: 0.4.0

grpc:
  host: 0.0.0.0
  port: 50054
  reuse_port: false

tls:
  enabled: false
  ca_cert: /etc/ssl/contextunity/ca.pem
  server_cert: /etc/ssl/contextunity/server.pem
  server_key: /etc/ssl/contextunity/server.key
  client_cert: ""       # mTLS (optional)
  client_key: ""

pki:
  db_path: /opt/contextshield/data/shield.db
  secret_backend: env   # env | postgres | vault
  secret_dsn: ""        # only if backend=postgres
  audit_log_path: /var/log/contextunity/shield-audit.jsonl

logging:
  level: INFO
  json: true

observability:
  otel_enabled: false
  otel_endpoint: ""
```

#### Router (`/etc/contextunity/router.yml`)

```yaml
service:
  name: contextrouter
  version: 0.8.0

grpc:
  host: 0.0.0.0
  port: 50050

endpoints:
  brain: localhost:50051
  worker: localhost:50052
  shield: localhost:50054  # empty = Shield disabled

redis:
  url: redis://localhost:6379/0

langfuse:
  enabled: false
  host: ""
  public_key: ""          # NOTE: if this is a secret, move to systemd-creds

logging:
  level: INFO
  json: true

observability:
  otel_enabled: false
  otel_endpoint: ""
```

#### Worker (`/etc/contextunity/worker.yml`)

```yaml
service:
  name: contextworker
  version: 0.5.0

grpc:
  host: 0.0.0.0
  port: 50052

endpoints:
  brain: localhost:50051
  router: localhost:50050

redis:
  url: redis://localhost:6379/0

temporal:
  host: localhost:7233
  namespace: default

logging:
  level: INFO
  json: true
```

#### View (`/etc/contextunity/view.yml`)

```yaml
service:
  name: contextview
  version: 0.3.0

django:
  debug: false
  allowed_hosts:
    - "*"
  csrf_trusted_origins:
    - "https://admin.example.com"

endpoints:
  brain: localhost:50051
  router: localhost:50050
  worker: localhost:50052

database:
  url: "postgresql://user:pass@localhost/brain"  # shared with Brain

redis:
  url: redis://localhost:6379/0

admin:
  port: 50056

logging:
  level: INFO
  json: true
```

### 2.3 Core implementation

Add to `contextunity.core.config`:

```python
import yaml
from pathlib import Path

_SYSTEM_CONFIG_DIR = Path("/etc/contextunity")
_USER_CONFIG_DIR = Path.home() / ".config" / "contextunity"


def _read_service_config(service: str) -> dict:
    """Load YAML config for a service.
    
    Priority: /etc/contextunity/{service}.yml > ~/.config/contextunity/{service}.yml
    Returns empty dict if no config file found (fall back to env).
    """
    for base in (_SYSTEM_CONFIG_DIR, _USER_CONFIG_DIR):
        path = base / f"{service}.yml"
        if path.is_file():
            return yaml.safe_load(path.read_text()) or {}
    return {}


def _get_nested(config: dict, *keys, default=None):
    """Safely traverse nested YAML config."""
    for key in keys:
        if not isinstance(config, dict):
            return default
        config = config.get(key)
        if config is None:
            return default
    return config
```

Then update `load_shared_config_from_env()`:

```python
def load_shared_config_from_env(service: str = "") -> SharedConfig:
    cfg = _read_service_config(service) if service else {}
    
    return SharedConfig(
        log_level=_get_nested(cfg, "logging", "level", default=os.getenv("LOG_LEVEL", "INFO")),
        log_json=_get_nested(cfg, "logging", "json", default=os.getenv("LOG_JSON", "false")),
        redis_url=_get_nested(cfg, "redis", "url", default=os.getenv("REDIS_URL")),
        # ... etc
    )
```

### 2.4 Ansible template

Create `roles/cu_service/templates/{svc}.yml.j2` per service:

```yaml
# {{ ansible_managed }}
service:
  name: context{{ svc }}

grpc:
  host: {{ svc_cfg.bind_host | default('0.0.0.0') }}
  port: {{ svc_cfg.port }}

{% if svc_cfg.endpoints is defined %}
endpoints:
{% for name, url in svc_cfg.endpoints.items() %}
  {{ name }}: {{ url }}
{% endfor %}
{% endif %}

logging:
  level: {{ svc_cfg.log_level | default('INFO') }}
  json: {{ svc_cfg.log_json | default('true') }}
```

Deploy task:

```yaml
- name: "{{ svc }} - Deploy service config"
  template:
    src: "{{ svc }}.yml.j2"
    dest: "/etc/contextunity/{{ svc }}.yml"
    owner: contextunity
    group: contextunity
    mode: "0644"
  notify: "restart {{ svc }}"
```

### 2.5 Migration strategy

> [!WARNING]
> YAML config is additive. `.env` continues to work unchanged. YAML values take priority when present.

1. **Phase 1** (now): `.env` remains primary. `_read_service_config()` returns `{}`. No behavior change.
2. **Phase 2**: Add `_read_service_config()` to `contextunity.core.config`. Services gain YAML reading with env fallback.
3. **Phase 3**: Create Ansible templates for each service. Deploy YAML alongside `.env`.
4. **Phase 4**: Remove non-secret values from `.env.j2` templates. YAML becomes canonical for config.
5. **Phase 5**: `.env` files contain only developer overrides and local dev defaults.

### 2.6 Files to modify

| File | Change |
|------|--------|
| `core/src/contextunity/core/config.py` | Add `_read_service_config()`, `_get_nested()` |
| `core/pyproject.toml` | Add `pyyaml` dependency |
| `shield/config.py` | Pass `service="shield"` to shared loader |
| `router/core/config/config.py` | Pass `service="router"` to shared loader |
| `worker/config.py` | Pass `service="worker"` to shared loader |
| `view/config/settings.py` | Pass `service="view"` to shared loader |
| `infrastructure/ansible/roles/cu_service/templates/*.yml.j2` | **[NEW]** Per-service YAML templates |
| `infrastructure/ansible/roles/cu_service/tasks/deploy_one.yml` | Add YAML deploy task |

### 2.7 Benefits

- **Structured and auditable**: YAML is self-documenting with categories
- **Type-safe**: Booleans, integers, lists parsed natively
- **Single source of truth**: Ansible generates the YAML → Python reads the YAML
- **Backward compatible**: `.env` remains the fallback, no breaking changes
- **Developer friendly**: Local dev uses `.env`, production uses YAML + systemd-creds

---

## Verification Plan

### Phase 1 (systemd-creds — DONE)

```bash
# Verify _read_credential() fallback logic
uv run python -c "from contextunity.core.config import _read_credential; assert _read_credential('x', 'fb') == 'fb'"

# Verify Shield config reads from shared security
cd services/shield && uv run pytest tests/ -v
```

### Phase 2 (YAML integration — TODO)

```bash
# Unit test: _read_service_config returns empty dict when no file
# Unit test: _read_service_config reads /etc/contextunity/shield.yml
# Unit test: YAML values override env vars
# Integration: service starts with YAML config only (no .env)
```
