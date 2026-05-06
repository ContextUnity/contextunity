# Systemd Deployment Architecture & Configuration Specification

> **Status**: ACTIVE PLAN — partially implemented
> **Priority**: HIGH
> **Created**: 2026-04-13 (Consolidated from multiple legacy infrastructure plans)
> **Scope**: All Backend Services (Router, Brain, Worker, View, Shield)

---

## 1. Problem Statement

Historically, deploying ContextUnity involved convoluted setups utilizing either `.env` files placed alongside source code or Docker/LXC containers with ambiguous lifecycles.
*   **Security Risks**: `.env` files in application directories are susceptible to LFI (Local File Inclusion) or accidental Git commits. They lack structure and type safety.
*   **Lifecycle Issues**: Abrupt process termination drops active gRPC connections or incomplete temporal tasks.
*   **Target Architecture**: We enforce a **100% native systemd** deployment managed idempotently via **Ansible**. Containers are deprecated for service execution.

This document unifies the standards for deployment idempotency, the 3-tier secret/configuration architecture, and service graceful shutdown mechanisms.

---

## 2. The 3-Tier Configuration Architecture

ContextUnity strictly enforces the following hierarchy to decouple secrets from unclassified environment data.

```
┌─────────────────────────────────────────────┐
│  Tier 1: systemd-creds (encrypted on disk)  │
│  Only absolute secrets. Read via            │
│  _read_credential() from contextunity.core. │
│                                             │
│  • SHIELD_MASTER_KEY, SHIELD_ENCRYPTION_KEY │
│  • CU_PROJECT_SECRET, REDIS_SECRET_KEY      │
│  • DJANGO_SECRET_KEY, LANGFUSE_SECRET_KEY   │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 2: YAML/TOML Config Files             │
│  Loaded via _read_service_file().           │
│                                             │
│  • gRPC endpoints, TLS certificates         │
│  • Log levels, telemetry endpoints          │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 3: .env (development fallback)        │
│  Default for local dev workflows only.      │
└─────────────────────────────────────────────┘
```

**Settings priority**: config file (YAML/TOML) > .env > defaults
**Secrets priority**: systemd-creds > env var > empty string

### 2.1 Systemd-creds Implementation (✅ COMPLETE)

**Code**: `contextunity.core.config.env._read_credential()` reads from systemd `LoadCredential` path with env fallback.

**Ansible**: `cu_service/tasks/deploy_one.yml` provisions encrypted credentials:
- Creates `/etc/credstore.encrypted/`
- Encrypts secrets via `systemd-creds encrypt` per `svc_cfg.credentials` list
- `service.j2` template injects `LoadCredentialEncrypted=` directives conditionally

**Used for**: `SHIELD_MASTER_KEY`, `CU_PROJECT_SECRET`, `REDIS_SECRET_KEY` (via `factory.py`).

### 2.2 YAML/TOML Service Configuration (⚠️ PARTIALLY COMPLETE)

**Code — ✅ DONE**: `contextunity.core.config.loader._read_service_file()` discovers config files named by service (`brain.yml`, `router.toml`).

Resolution order (first file wins):

1. `CU_{SERVICE}_CONFIG_FILE` env → explicit file path
2. `CONTEXTUNITY_CONFIG_DIR` / `CU_CONFIG_DIR` env → directory override
3. `.contextunity/{service}.yml|toml` → project-local
4. `~/.contextunity/{service}.yml|toml` → user-local
5. `/etc/contextunity/{service}.yml|toml` → system / Ansible

Secret-like keys are automatically stripped from loaded files. Each service has a `{service}.yaml.example` template.

**Ansible — ❌ NOT DONE**: The Ansible `cu_service` role does NOT deploy YAML config files. Production still relies entirely on `.env` via `EnvironmentFile=`. To complete Tier 2:

- [ ] Create Jinja templates for YAML configs (`brain.yml.j2`, `router.yml.j2`, etc.)
- [ ] Add Ansible task in `deploy_one.yml` to render and deploy to `/etc/contextunity/{service}.yml`
- [ ] Create `/etc/contextunity/` directory in the role
- [ ] Migrate non-secret settings from `{service}.env.j2` → `{service}.yml.j2`
- [ ] Keep `EnvironmentFile=` in `service.j2` for secrets-only `.env` (reduced set)
- [ ] Verify services load correctly with YAML + minimal `.env`

**CLI — ❌ NOT DONE**: Future `contextunity` CLI tool for managing config directories is not yet implemented. Current CLI is `contextunity-core` (limited to `mint` and utility commands).

### 2.3 Core Config Package (✅ COMPLETE)

`contextunity.core.config` package:

- `models.py` — `SharedSecurityConfig`, `SharedConfig`, `ServiceConfig` (Pydantic)
- `env.py` — `get_env`, `get_bool_env`, `set_env_default`, `_read_credential`
- `loader.py` — `_read_service_file`, `_load_config_file` (YAML + TOML discovery)
- `factory.py` — `load_shared_config_from_env`, `load_service_config`, `get_core_config`

All services inherit `ServiceConfig` and use `load_service_config()` factory. 48 tests.

---

## 3. Idempotent Ansible Orchestration (✅ COMPLETE)

Two-role architecture in `infrastructure/ansible/`:

### `contextunity` role — code sync
1. Syncs `packages/core/` to `/opt/contextunity/core/` (shared by all services)
2. Syncs each service to `/opt/contextunity/{svc}/`
3. Patches `pyproject.toml` workspace references → path references
4. Creates venv, installs `contextunity-core` + service via `uv pip install`

### `cu_service` role — configuration & lifecycle
1. Deploys `.env` from per-service Jinja template (`brain.env.j2`, `router.env.j2`...)
2. Provisions encrypted systemd credentials if `svc_cfg.credentials` defined
3. Renders `service.j2` → `/etc/systemd/system/contextunity-{svc}.service`
4. Optional extra units (e.g. `extra_contextunity-worker-temporal.service.j2`)
5. Django migrations for `view` service only
6. Enables, starts, health-checks port

### Playbooks
- `site.yml` — full infrastructure (OS packages, Postgres, Redis, Temporal, code, services)
- `deploy.yml` — fast code-only (rsync + restart, no OS changes)

---

## 4. Native Graceful Shutdown & Health (✅ COMPLETE)

### 4.1 gRPC Interception (Router, Brain, Shield)
Implemented in `contextunity.core.grpc_utils`:
- `graceful_shutdown()` — registers `SIGTERM`/`SIGINT` handlers via `asyncio` event loop
- `start_grpc_server()` — bind port + start + register in Redis for discovery
- Supports pre-shutdown hooks (e.g. drain bidi streams), configurable grace period, heartbeat task cancellation

### 4.2 Temporal Worker Draining
`contextunity.worker` triggers its internal cancellation token to finalize active workflow/activity boundaries before shutting down.

### 4.3 Systemd Integration
`service.j2` enforces:
```ini
[Service]
TimeoutStopSec={{ svc_cfg.stop_timeout | default(15) }}
KillMode=mixed
KillSignal=SIGTERM
Restart=on-failure
RestartSec=5s
```

Plus hardening: `NoNewPrivileges=true`, `ProtectSystem=strict`, `PrivateTmp=true`.

---

## 5. Remaining Work

| Item | Status | Effort |
|------|--------|--------|
| Ansible YAML config deployment | ❌ Not started | Medium — Jinja templates + deploy task |
| Reduce `.env.j2` to secrets-only | ❌ Not started | Low — after YAML deploy works |
| `contextunity` CLI config management | ❌ Not started | High — new CLI tool |
| Remove `EnvironmentFile=` from `service.j2` | ❌ Blocked | After YAML migration complete |
