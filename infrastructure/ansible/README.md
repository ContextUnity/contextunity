# ContextUnity — Ansible Deployment

Production deployment of ContextUnity onto Proxmox LXC containers.

## Architecture

Each service deploys to its own isolated directory:

```
/opt/cu/brain/              /opt/cu/router/
├── pyproject.toml              ├── pyproject.toml
├── uv.lock                     ├── uv.lock
├── services/                   ├── services/
│   ├── cu/core/            │   ├── cu/core/
│   └── cu/brain/           │   └── cu/router/
├── certs/                      ├── certs/
└── .venv/                      └── .venv/
```

```
┌──────────────────────────────────────────────────────────────────┐
│  Proxmox VE (pve1)                                               │
│                                                                  │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐              │
│  │  cu-data     │  │  cu-infra    │  │  cu-brain    │              │
│  │  .77.120     │  │  .77.121     │  │  .77.123     │              │
│  │  PostgreSQL  │  │  Redis       │  │  Brain gRPC  │              │
│  │              │  │  Temporal    │  │  :50051      │              │
│  └─────────────┘  └─────────────┘  └─────────────┘              │
│                                                                  │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐              │
│  │  cu-router   │  │  cu-worker   │  │  cu-forge    │              │
│  │  .77.124     │  │  .77.125     │  │  .77.126     │              │
│  │  Router gRPC │  │  Worker gRPC │  │  Django :8300│              │
│  │  :50050      │  │  :50052      │  │              │              │
│  └─────────────┘  └─────────────┘  └─────────────┘              │
│                                                                  │
│  ┌─────────────┐                                                    │
│  │  cu-shield   │                                                    │
│  │  .77.122     │                                                    │
│  │  Shield gRPC │                                                    │
│  │  :50054      │                                                    │
│  └─────────────┘                                                    │
└──────────────────────────────────────────────────────────────────┘
```

## Prerequisites

- **Control machine**: SSH agent with deploy key loaded (`ssh-add -l`)
- **Proxmox VE** 8+ with API token created
- **Ansible** 2.13+ with collections:
  ```bash
  ansible-galaxy collection install community.general community.postgresql
  ```

## Quick Start

### 1. Provision Containers (Pulumi)

```bash
cd infrastructure/pulumi

# Create .env from example
cp .env.example .env
# Edit with your Proxmox API credentials
vim .env

# Deploy
set -a; source .env; set +a
export PULUMI_CONFIG_PASSPHRASE=""
pulumi up
```

This creates 8 LXC containers and generates `ansible/inventory/hosts.yml`.

### 2. Configure Secrets

```bash
cd infrastructure/ansible
cp inventory/group_vars/all_secrets.yml.example inventory/group_vars/all_secrets.yml
vim inventory/group_vars/all_secrets.yml

# Required secrets:
#   postgres_password      — PostgreSQL superuser password
#   brain_database_url     — Brain database connection string
#   forge_project_secret   — ContextForge project HMAC (contextshield create-forge)
#   vault_langfuse_public_key — Langfuse public key (ContextRouter observability)
#   vault_langfuse_secret_key — Langfuse secret key (ContextRouter observability)

# Encrypt secrets (recommended):
ansible-vault encrypt inventory/group_vars/all_secrets.yml
```

### 3. Deploy Services (Ansible)

```bash
cd infrastructure/ansible
ansible-playbook playbooks/site.yml
# Or with vault:
ansible-playbook playbooks/site.yml --ask-vault-pass
```

### 4. Verify

```bash
# SSH into any container
ssh cu-brain
ssh cu-data

# Check services
ssh cu-brain systemctl status contextbrain
ssh cu-infra systemctl status temporal
```

## Deployment Model

**No shared monorepo on remote hosts.** Each service is deployed independently:

| Service | Remote Path | Contents |
|---------|------------|----------|
| Brain | `/opt/cu/brain/` | contextcore + contextbrain |
| Router | `/opt/cu/router/` | contextcore + contextrouter |
| Worker | `/opt/cu/worker/` | contextcore + contextworker |
| View | `/opt/cu/view/` | contextcore + contextview |
| Shield | `/opt/cu/shield/` | contextcore + contextshield |
| Workshop | `/opt/cu/workshop/` | contextcore + contextworkshop |

Each directory contains:
- `pyproject.toml` + `uv.lock` — root workspace config for `uv sync`
- `services/cu/core/` — shared kernel
- `services/context<svc>/` — service-specific code
- `certs/` — TLS certificates (when enabled)
- `.venv/` — Python virtual environment (created by `uv sync`)

## Fast Deploy (Code-Only)

```bash
# Update all hosts (rsync + restart)
ansible-playbook playbooks/deploy.yml

# Specific host
ansible-playbook playbooks/deploy.yml --limit cu-brain

# Force dependency reinstall
ansible-playbook playbooks/deploy.yml -e cu_force_install=true
```

## Selective Deployment

```bash
# Data layer only
ansible-playbook playbooks/site.yml --tags data

# App services only
ansible-playbook playbooks/site.yml --tags app

# Sync code only (no restart)
ansible-playbook playbooks/site.yml --tags sync

# Specific host
ansible-playbook playbooks/site.yml --limit cu-brain
```

## Roles

| Role | Hosts | Description |
|------|-------|-------------|
| `common` | all | Base packages, timezone, NTP, user creation |
| `uv` | app hosts | UV Python package manager |
| `postgres` | cu-data | PostgreSQL 16 + extensions (pgvector, pg_trgm) |
| `redis` | cu-infra | Redis 7 with tuned settings |
| `temporal` | cu-infra | Temporal Server + CLI + PostgreSQL databases |
| `contextunity` | app hosts | Rsync code to /opt/context<svc>/, install deps |
| `cu_service` | app hosts | Deploy .env, systemd units, TLS certs |

## Inter-Service Connections (.env)

The `cu_service` role generates `.env` files with correct host addresses:

| Service | Connects To |
|---------|------------|
| Brain | PostgreSQL, Redis |
| Router | **Brain**, Redis, **Langfuse** |
| Worker | **Brain**, **Router**, Temporal, Redis |
| View | **Brain**, **Router**, Redis |
| Shield | (standalone, Redis optional) |

All `.env` files are deployed to `<svc_install_dir>/.env` with mode `0600`.
YAML config files are deployed to `<svc_install_dir>/<svc>.yml` (service CWD) with mode `0640`.

## Database Layout

| Database | Host | Users |
|----------|------|-------|
| `contextunity` | cu-data (:5432) | Brain, Router, View |
| `temporal` | cu-data (:5432) | Temporal Server |
| `temporal_visibility` | cu-data (:5432) | Temporal Server |

## Redis Layout

All services share **one Redis instance** on `cu-infra:6379` (DB 0) with isolated key prefixes:

| Service | Prefix | Purpose |
|---------|--------|---------|
| Brain | `emb:{sha256}` | Embedding cache (semantic) |
| Router | `checkpoint:dispatcher:{id}` | LangGraph checkpoints |
| Router | `rl:{identifier}` | LLM rate limiter |
| Router | `query:{tenant}:{hash}` | Query cache |
| Router | `session:{tenant}:{id}` | Session memory |
| Shield | `contextunity:revoked:{...}` | Token revocation list |

---

## Langfuse Observability (Router)

Langfuse is configured for the Router service via `.env`:

```
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com
LANGFUSE_PROJECT_ID=...           # Router's own project (fallback)
LANGFUSE_ENVIRONMENT=stage
LANGFUSE_SERVICE_NAME=contextrouter
```

**Per-project tracing:** Router tracing is **disabled by default**. Projects opt-in
by passing `langfuse_enabled: true` in request metadata. This ensures each project's
traces are isolated — Router never traces without explicit project consent.

Keys are stored in `all_secrets.yml` (vault-encrypted):
- `vault_langfuse_public_key`
- `vault_langfuse_secret_key`

Langfuse is an **optional dependency** — installed via the `observability` extra:
```yaml
# inventory/group_vars/all.yml
cu_service_extras:
  router:
    - observability  # includes langfuse
```

---

## gRPC TLS (mTLS)

TLS is **enabled by default** (`grpc_tls_enabled: true`).
The complete local `.env` fallback block is documented in
`../.env.services.example`; production deployments should still source secrets
from systemd credentials / Ansible Vault, not plaintext env files.

### Step 1: Generate Certificates

```bash
cd infrastructure
./scripts/generate-certs.sh ./ansible/roles/cu_service/files/certs 365
```

This creates in `roles/cu_service/files/certs/`:
```
ca.crt, ca.key
brain.crt, brain.key, router.crt, router.key,
shield.crt, shield.key, worker.crt, worker.key,
view.crt, view.key,
workshop.crt, workshop.key, client.crt, client.key
```

### Step 2: Encrypt CA Key

```bash
ansible-vault encrypt ansible/roles/cu_service/files/certs/ca.key
```

### Step 3: Deploy with Vault

```bash
# Interactive password
ansible-playbook playbooks/site.yml --ask-vault-pass

# Or with password file
ansible-playbook playbooks/site.yml --vault-password-file ~/.vault_pass
```

### Step 4: Verify

```bash
ssh cu-brain journalctl -u contextbrain --no-pager -n 5
# Should show: "Starting ContextBrain Service on [::]:50051 with TLS"

ssh cu-brain ls -la /opt/cu/brain/certs/
# Should have: ca.crt, brain.crt, brain.key, client.crt, client.key
```

### Emergency TLS Disable

```yaml
# inventory/group_vars/all.yml
grpc_tls_enabled: false
```

```bash
ansible-playbook playbooks/site.yml
# Services restart in insecure mode
```

## SSH Access

SSH config is auto-generated at `~/.ssh/config.d/contextunity`:

```
ssh cu-data      # PostgreSQL host
ssh cu-infra     # Redis + Temporal
ssh cu-brain     # Brain service
ssh cu-router    # Router service
ssh cu-worker    # Worker service
ssh cu-forge     # Forge dashboard + unified MCP
ssh cu-shield    # Shield service
```

## Troubleshooting

### Containers unreachable
```bash
# Check SSH key
ssh-add -l
# Should show contextunity key

# Test direct connection
ssh -i ~/.ssh/keys/contextunity root@192.168.77.120
```

### Service won't start
```bash
ssh cu-brain journalctl -u contextbrain -n 50 --no-pager
```

### Check where services are installed
```bash
ssh cu-brain ls -la /opt/cu/brain/
ssh cu-router ls -la /opt/cu/router/
```

### Pulumi state issues
```bash
cd infrastructure/pulumi
set -a; source .env; set +a
export PULUMI_CONFIG_PASSPHRASE=""
pulumi stack export | python3 -m json.tool | head -50
```

### Regenerate inventory
```bash
cd infrastructure/pulumi
pulumi up --yes  # Regenerates ansible/inventory/hosts.yml
```
