# Systemd Deployment Architecture & Configuration Specification

> **Status**: ACTIVE PLAN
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
│  _read_credential() from contextunity.core.           │
│                                             │
│  • SHIELD_MASTER_KEY, SHIELD_ENCRYPTION_KEY │
│  • CU_PROJECT_SECRET, REDIS_SECRET_KEY      │
│  • DJANGO_SECRET_KEY, LANGFUSE_SECRET_KEY   │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 2: YAML Configuration (/etc/contextunity)│
│  Loaded via _read_service_config().          │
│                                             │
│  • gRPC endpoints, TLS certificates         │
│  • Log levels, telemetry endpoints          │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 3: .env (development fallback)        │
│  Default for local dev workflows only.      │
└─────────────────────────────────────────────┘
```

**Priority order**: systemd-creds > YAML > .env > defaults

### 2.1 Systemd-creds Implementation (✅ COMPLETE)
Secrets are placed at `/etc/credstore.encrypted/{svc}_{credential_name}` by Ansible via vault decryption, injected using systemd's `LoadCredentialEncrypted=`. The application physical user cannot read these files; systemd loads them briefly in memory.

### 2.2 YAML Service Configuration (📋 PLANNED)
Configs are structured YAML (e.g., `/etc/contextunity/router.yml`) natively supporting nesting, comments, and typed values.
Implementation involves adding `_read_service_config()` logic in `contextunity.core.config` leveraging `yaml.safe_load`.

*Note: This formally deprecates the usage of systemd `EnvironmentFile=` with root-only `.env` files in production, resolving structural limitations.*

---

## 3. Idempotent Ansible Orchestration

The Ansible deployment uses a thin-client philosophy. To maintain sanity:
1. **Host Prep**: Standard dependencies (`uv`, Git).
2. **Standardized Units**: Daemons (Router, Brain) maintain identical template configurations.
3. **Execution Nodes (Worker)**: `contextunity.worker` uses generic templates focusing strictly on initializing the `temporalio` worker payload (`WorkingDirectory=/opt/contextunity/services/worker` and `ExecStart=uv run python -m contextunity.worker`).
4. **Zero-Downtime Reload**: Fast-path deployment playbooks rely on `uv sync --frozen` to safely lock states without structural container rebuilds.

---

## 4. Native Graceful Shutdown & Health

`systemd` intrinsically monitors process aliveness, negating the need for orchestrated liveness probes. However, we must intercept `systemctl stop` (`SIGTERM`) gracefully.

### 4.1 gRPC Interception (Router, Brain, Shield)
Python processes must wire `SIGTERM` handlers to stop the gRPC server smoothly:
```python
# contextunity.core/health.py
async def serve_with_graceful_shutdown(server: grpc.aio.Server, grace_period_seconds: int = 15):
    await server.start()
    async def _shutdown():
        await server.stop(grace=grace_period_seconds)
    asyncio.get_event_loop().add_signal_handler(signal.SIGTERM, lambda: asyncio.ensure_future(_shutdown()))
    await server.wait_for_termination()
```

### 4.2 Temporal Worker Draining
`contextunity.worker` triggers its internal cancellation token to finalize active workflow/activity boundaries before shutting down.

### 4.3 Systemd Integration
Unit files must allow the python grace period to clear:
```ini
[Service]
# Allow up to 30 seconds for gracefully draining queries before SIGKILL
TimeoutStopSec=30
```
