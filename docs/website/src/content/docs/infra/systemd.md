---
title: Systemd Ansible Deployment
description: Native deployment strategy for ContextUnity infrastructure.
---

ContextUnity defines a **100% native systemd** deployment pipeline managed neutrally and idempotently via Ansible configuration management. Docker is strictly deprecated for operational service runtimes inside production deployments, ensuring that your host recovers robustly and performs bare-metal speed native memory management.

## Declarative Pipeline

1. **Host Environment Prep**: The `infrastructure/ansible` module securely bootstraps your host (LXC, VPS, cloud), installing basic dependencies such as `uv`, Git, and the optional static PostgreSQL/Redis core infrastructure elements.
2. **ContextUnity Sourcing**: The monorepo is idempotently cloned via `git`.
3. **Template Segregation**: Jinja2 bindings within the Ansible playbook inject target-specific `.env.services` parameters securely via `Ansible Vault`, completely bypassing plaintext configuration disk drops.
4. **Parameterized Service Grids**: Dynamic `systemd` templates, e.g., `contextbrain@.service` and `contextworker@.service`, iterate to spin up identical processes mapping to variable instance targets (`shared`, `commerce`, `news`).

## Systemd Process Orchestration

ContextUnity horizontal scalability pivots directly from native Linux templates `@`:

```ini
ExecStart=/opt/contextunity/services/contextbrain/uv run python -m contextbrain
Restart=on-failure
RestartSec=5s
TimeoutStopSec=30
```

Every service strictly enforces `Restart=on-failure` policies with a required `TimeoutStopSec=30` graceful shutdown capability. ContextUnity routes logging out of native system files to pipe logs exclusively onto `journald` to natively support global telemetry extraction loops.
