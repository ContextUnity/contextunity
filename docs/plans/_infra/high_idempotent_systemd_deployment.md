# Idempotent Deployment: Native systemd (Ansible)

> **Status**: ACTIVE PLAN
> **Created**: 2026-02-16
> **Updated**: 2026-04-01
> **Priority**: HIGH

---

## 1. Problem Statement

Historically, deploying ContextUnity involved convoluted setups. The target architecture strictly enforces a **100% native systemd** deployment managed neutrally via **Ansible**. 
Containers (Docker/LXC) are entirely deprecated for service execution.

---

## 2. Target Architecture (Configuration Management)

1. **Host Environment Prep**: Ansible installs base dependencies (`uv`, Git, system dependencies).
2. **Environment Segregation**: Ansible Vault renders target-specific `.env.services` templates locally, keeping plaintext secrets entirely off Git disks.
3. **Idempotent Application**: Services are reloaded or restated safely natively through Linux capabilities only if structural variables changed.

---

## 3. Thin-Client Philosophy

Previously we attempted to build complex parameterized abstract arrays (`service@commerce` etc.). To maintain sanity:

### Routing Services (Router, Brain)
These maintain consistent standard `systemd` units.

### The Execution Node (contextunity.worker)
**contextunity.worker** is deployed strictly as an intentionally primitive process.
Because the worker is just a remote Temporal client, the infrastructure intentionally avoids over-engineered parameterized systems.
- Utilizes a single generic `contextunity.worker.service` file template.
- Execution payload: `WorkingDirectory=/opt/contextunity/services/worker` and `ExecStart=uv run python -m contextunity.worker`.
- Complex multi-purpose nodes simply define different standard Temporal Task Queues within their individual `.env.services` declaration rather than managing custom daemon template matrices.

---

## 4. Operational Workflow

For minor rapid updates, a decoupled fast-path playbook solely performs a Git checkout, executes `uv sync --frozen` to safely synchronize dependency lockfiles, and sends basic `systemctl restart` events.
