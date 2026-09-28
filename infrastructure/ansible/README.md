README.md 338L
# ContextUnity — Ansible Deployment
Production deployment of ContextUnity onto Proxmox LXC containers.
## Architecture
Each service deploys to its own isolated directory:
... [lean-ctx: omitted 10 lines]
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
... [lean-ctx: omitted 2 lines]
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
... [lean-ctx: omitted 1 lines]
### 2. Configure Secrets
```bash
cd infrastructure/ansible
cp inventory/group_vars/all_secrets.yml.example inventory/group_vars/all_secrets.yml
vim inventory/group_vars/all_secrets.yml

# Required secrets:
#   postgres_password      — PostgreSQL superuser password
#   postgres_dsn           — Brain database connection string
#   forge_project_secret   — ContextForge project HMAC (contextshield create-forge)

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
... [lean-ctx: omitted 3 lines]
| Router | `/opt/cu/router/` | contextcore + contextrouter |
| Worker | `/opt/cu/worker/` | contextcore + contextworker |
| View | `/opt/cu/view/` | contextcore + contextview |
| Shield | `/opt/cu/shield/` | contextcore + contextshield |
| Workshop | `/opt/cu/workshop/` | contextcore + contextworkshop |
... [lean-ctx: omitted 1 lines]
- The controller checks root `uv.lock` with `uv export --offline --locked` for each
  deployed service and its configured extras. It transfers hashed third-party
  requirements to each host. Remote `uv pip install` requires matching hashes
  and wheels; local Core and service wheels build without isolation and install
  without an index or dependency resolution. The `deploy-build` lock group pins
  the local wheel build backends. A stale or missing lock stops deployment before
  the existing virtual environment is removed.
... [lean-ctx: omitted 4 lines]
## Fast Deploy (Code-Only)
```bash
# Update all hosts (rsync + restart)
ansible-playbook playbooks/deploy.yml

# Specific host
ansible-playbook playbooks/deploy.yml --limit cu-brain

# The role creates a clean virtual environment from locked dependencies.
```
## Register a Project

Run `register_tenant.yml` with an absolute output path inside a controller-owned
directory with mode `0700`:

```bash
mkdir -p "$HOME/.local/share/contextunity/registrations"
chmod 700 "$HOME/.local/share/contextunity/registrations"
ansible-playbook playbooks/register_tenant.yml \
  -e registration_output_path="$HOME/.local/share/contextunity/registrations/project-registration.txt"
```

The output directory cannot be a symlink, and the output file must not exist
before registration. Ansible writes the Shield
CLI output, including the generated HMAC secret and admin token, to that file
with mode `0600`. It does not print those values in Ansible output, including
verbose runs. Transfer the values to the project's secret store, then remove
the local file according to the operator's secret-handling procedure.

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
... [lean-ctx: omitted 1 lines]
| `common` | all | Base packages, timezone, NTP, user creation |
... [lean-ctx: omitted 1 lines]
| `postgres` | cu-data | PostgreSQL 16 + extensions (pgvector, pg_trgm) |
... [lean-ctx: omitted 1 lines]
| `temporal` | cu-infra | Temporal Server + CLI + PostgreSQL databases |
| `contextunity` | app hosts | Rsync code to /opt/context<svc>/, install deps |
... [lean-ctx: omitted 1 lines]
## Inter-Service Connections (.env)
The `cu_service` role generates `.env` files with correct host addresses:
... [lean-ctx: omitted 4 lines]
| Worker | **Brain**, **Router**, Temporal, Redis, optional C0 S3-compatible artifact archive |
... [lean-ctx: omitted 2 lines]
All `.env` files are deployed to `<svc_install_dir>/.env` with mode `0600`.
YAML config files are deployed to `<svc_install_dir>/<svc>.yml` (service CWD) with mode `0640`.
## Database Layout
| Database | Host | Users |
... [lean-ctx: omitted 1 lines]
| `contextunity` | cu-data (:5432) | Brain, Router, View |
... [lean-ctx: omitted 1 lines]
| `temporal_visibility` | cu-data (:5432) | Temporal Server |
## Redis Layout
All services share **one Redis instance** on `cu-infra:6379` (DB 0) with isolated key prefixes:
Redis binds to loopback and the `cu-infra` private inventory address with
`protected-mode yes`. The firewall allows TCP 6379 only from the IP addresses
of hosts in `cu_app`; it removes the old unrestricted rule after adding those
specific rules. Before a data-role rollout, verify that the inventory addresses
match the source IPs that the app hosts use to reach `cu-infra`.
... [lean-ctx: omitted 2 lines]
| Brain | `emb:{sha256}` | Embedding cache (semantic) |
| Router | `checkpoint:dispatcher:{id}` | LangGraph checkpoints |
... [lean-ctx: omitted 3 lines]
| Shield | `contextunity:revoked:{...}` | Token revocation list |
... [lean-ctx: omitted 1 lines]
## OTLP Observability (Router)
Brain's terminal Execution Trace remains required for every graph outcome.
External export defaults to `disabled`; an operator may define a C0
`ExporterProfile` with an HTTPS OTLP endpoint, credential environment reference,
project allowlist, redaction ceiling, and bounded queue/retry settings. Projects
... [lean-ctx: omitted 3 lines]
protected model-I/O artifacts, or UDB evidence. Store OTLP and object-store
... [lean-ctx: omitted 3 lines]
## gRPC TLS (mTLS)
TLS is **enabled by default** (`grpc_tls_enabled: true`).
The complete local `.env` fallback block is documented in
`../.env.services.example`; production deployments should still source secrets
... [lean-ctx: omitted 1 lines]
### Step 1: Generate Certificates
```bash
cd infrastructure
./scripts/generate-certs.sh ./ansible/roles/cu_service/files/certs 365
```
... [lean-ctx: omitted 1 lines]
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


[lean-ctx] full source: read "/home/oleksii/ContextUnity/worktrees/contextunity-test-refactor/infrastructure/ansible/README.md" directly (no MCP)  ·  or ctx_read("/home/oleksii/ContextUnity/worktrees/contextunity-test-refactor/infrastructure/ansible/README.md", mode="full")
