# ContextUnity — Ansible Deployment

Production deployment of ContextUnity onto Proxmox LXC containers.

## Architecture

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
│  │  cu-router   │  │  cu-worker   │  │  cu-view     │              │
│  │  .77.124     │  │  .77.125     │  │  .77.126     │              │
│  │  Router gRPC │  │  Worker gRPC │  │  Django :8000│              │
│  │  :50050      │  │  :50052      │  │              │              │
│  └─────────────┘  └─────────────┘  └─────────────┘              │
│                                                                  │
│  ┌─────────────┐  ┌─────────────┐                                │
│  │  cu-shield   │  │  cu-zero     │                                │
│  │  .77.122     │  │  .77.127     │                                │
│  │  Shield gRPC │  │  Zero + MCP  │                                │
│  │  :50053      │  │  :50054/:8080│                                │
│  └─────────────┘  └─────────────┘                                │
└──────────────────────────────────────────────────────────────────┘
```

## Prerequisites

- **Control machine**: SSH agent with GitHub key loaded (`ssh-add -l`)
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

### 2. Deploy Services (Ansible)

```bash
cd infrastructure/ansible
ansible-playbook -i inventory/hosts.yml playbooks/site.yml
```

### 3. Verify

```bash
# SSH into any container
ssh cu-brain
ssh cu-data

# Check services
ssh cu-brain systemctl status contextbrain
ssh cu-infra systemctl status temporal
```

## Selective Deployment

```bash
# Data layer only
ansible-playbook playbooks/site.yml --tags data

# App services only
ansible-playbook playbooks/site.yml --tags app

# Specific host
ansible-playbook playbooks/site.yml --limit cu-brain

# Specific service
ansible-playbook playbooks/site.yml --tags brain
```

## Roles

| Role | Hosts | Description |
|------|-------|-------------|
| `common` | all | Base packages, timezone, NTP, user creation |
| `uv` | app hosts | UV Python package manager |
| `postgres` | cu-data | PostgreSQL 16 + extensions (pgvector, pg_trgm) |
| `redis` | cu-infra | Redis 7 with tuned settings |
| `temporal` | cu-infra | Temporal Server + CLI + PostgreSQL databases |
| `tls` | app hosts | TLS certificate deployment (when enabled) |
| `contextunity` | app hosts | Clone monorepo, install dependencies |
| `brain` | cu-brain | ContextBrain gRPC service |
| `router` | cu-router | ContextRouter gRPC service |
| `worker` | cu-worker | ContextWorker + Temporal workers |
| `view` | cu-view | ContextView Django dashboard |
| `shield` | cu-shield | ContextShield security authority |
| `zero` | cu-zero | ContextZero privacy proxy + Workshop MCP |
| `workshop` | cu-zero | ContextWorkshop MCP server |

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

## gRPC TLS (mTLS)

TLS is **disabled by default** (`grpc_tls_enabled: false`). Enable for production.

### Step 1: Generate Certificates

```bash
cd infrastructure
./scripts/generate-certs.sh ./ansible/roles/tls/files/certs 365
```

This creates in `roles/tls/files/certs/`:
```
ca.crt, ca.key
brain.crt, brain.key, router.crt, router.key,
shield.crt, shield.key, worker.crt, worker.key,
view.crt, view.key, zero.crt, zero.key,
workshop.crt, workshop.key, client.crt, client.key
```

### Step 2: Encrypt CA Key

```bash
ansible-vault encrypt ansible/roles/tls/files/certs/ca.key
# Remember the vault password — needed for every deploy
```

### Step 3: Enable TLS

```yaml
# inventory/group_vars/all.yml (for all hosts)
grpc_tls_enabled: true
```

Or per-environment:
```yaml
# inventory/group_vars/production.yml
grpc_tls_enabled: true
```

### Step 4: Deploy with Vault

```bash
# Interactive password
ansible-playbook playbooks/site.yml --ask-vault-pass

# Or with password file
ansible-playbook playbooks/site.yml --vault-password-file ~/.vault_pass
```

### Step 5: Verify

```bash
ssh cu-brain journalctl -u contextbrain --no-pager -n 5
# Should show: "Starting ContextBrain Service on [::]:50051 with TLS"

ssh cu-brain ls -la /opt/contextunity/certs/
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
ssh cu-view      # View dashboard
ssh cu-shield    # Shield service
ssh cu-zero      # Zero + Workshop
```

## Troubleshooting

### Containers unreachable
```bash
# Check SSH key
ssh-add -l
# Should show contextunity-infra key

# Test direct connection
ssh -i ~/.ssh/keys/contextunity root@192.168.77.120
```

### Service won't start
```bash
ssh cu-brain journalctl -u contextbrain -n 50 --no-pager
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
