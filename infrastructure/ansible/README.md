# ContextUnity — Ansible Deployment

Production deployment of ContextUnity onto Proxmox LXC containers.

## Architecture

Each service deploys to its own isolated directory under `cu_install_prefix`
(`/opt/contextunity/`). Core is synced once to `/opt/contextunity/core/`:

```
/opt/contextunity/core/         /opt/contextunity/router/
└── src/ (contextunity-core)     ├── src/ (contextunity-router)
                                 ├── router.yml
/opt/contextunity/brain/         ├── .env
├── src/ (contextunity-brain)    ├── requirements.lock
├── brain.yml                    ├── certs/
├── .env                         └── .venv/
├── requirements.lock
├── certs/
└── .venv/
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
│  │  Router gRPC │  │  Worker gRPC │  │  Starlette   │              │
│  │  :50050      │  │  :50052      │  │  :8300       │              │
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

This creates the LXC containers and generates `ansible/inventory/hosts.yml`.
Git ignores that file; only `hosts.yml.example` is tracked.

Ansible verifies SSH host keys (`host_key_checking = True`) and connects as the
non-root `cu-deploy` user; neither `ansible.cfg` nor any play escalates by
default (tasks and handlers declare `become`). Before the first play, add each
host key to `~/.ssh/known_hosts` after checking it against the container
console, then create the deploy user once per container (as root, from the
Proxmox console):

```bash
useradd --create-home --shell /bin/bash cu-deploy
install -d -m 0700 -o cu-deploy -g cu-deploy ~cu-deploy/.ssh
install -m 0600 -o cu-deploy -g cu-deploy /root/.ssh/authorized_keys ~cu-deploy/.ssh/
echo 'cu-deploy ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/cu-deploy
chmod 0440 /etc/sudoers.d/cu-deploy
```

### 2. Configure Secrets

```bash
cd infrastructure/ansible
cp inventory/group_vars/all/secrets.yml.example inventory/group_vars/all/secrets.yml
vim inventory/group_vars/all/secrets.yml

# Required secrets:
#   postgres_password      — PostgreSQL superuser password
#   postgres_dsn           — Brain database connection string
#   forge_project_secret   — ContextForge project HMAC
#   shield_master_key      — Shield Fernet master key
#   vault_brain_db_password     — brain PostgreSQL role password
#   vault_temporal_db_password  — temporal PostgreSQL role password
#   vault_forge_session_secret  — Forge FORGE_SESSION_SECRET (all three required, no defaults)

# Encrypt secrets (recommended):
ansible-vault encrypt inventory/group_vars/all/secrets.yml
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
ssh cu-brain systemctl status contextunity-brain
ssh cu-infra systemctl status temporal
```

## Deployment Model

**No shared monorepo on remote hosts.** Each service is deployed independently
from `cu_service_config` in
[`inventory/group_vars/all/vars.yml`](inventory/group_vars/all/vars.yml):

| Service | Remote path | systemd unit | Entrypoint |
|---------|-------------|--------------|------------|
| Brain | `/opt/contextunity/brain/` | `contextunity-brain` | `contextbrain serve` |
| Router | `/opt/contextunity/router/` | `contextunity-router` | `contextrouter serve` |
| Worker | `/opt/contextunity/worker/` | `contextunity-worker`, `contextunity-worker-temporal` | `contextworker serve` |
| Shield | `/opt/contextunity/shield/` | `contextunity-shield` | `contextshield serve` |
| Forge | `/opt/contextunity/forge/` | `contextunity-forge` | `contextunity-forge` |

- The controller checks root `uv.lock` with `uv export --offline --locked` for each
  deployed service and its configured extras. It transfers hashed third-party
  requirements to each host. Remote `uv pip install` requires matching hashes
  and wheels; local Core and service wheels build without isolation and install
  without an index or dependency resolution. The `deploy-build` lock group pins
  the local wheel build backends. A stale or missing lock stops deployment before
  the existing virtual environment is removed.
- Secrets listed under a service's `credentials` are encrypted into the
  systemd credential store and loaded with `LoadCredentialEncrypted`; services
  read them through `CREDENTIALS_DIRECTORY` (see
  [the environment reference](../../docs/environment.md)).

The Forge env template binds `FORGE_HTTP_HOST=0.0.0.0`. Forge refuses a
non-loopback bind without `FORGE_SESSION_SECRET`, so `forge.env.j2` renders it
from the required vault variable `vault_forge_session_secret`. Forge also serves
HTTPS itself with `FORGE_HTTP_TLS_MODE=native`, using the per-service
`certs/forge.crt` and `certs/forge.key` deployed by `cu_service`
(`FORGE_HTTP_TLS_CERT_FILE`/`FORGE_HTTP_TLS_KEY_FILE`); plaintext
`local-dev-plaintext` belongs only to the local-dev compose profile, and the
Forge image sets no TLS mode. Secret-bearing tasks set
`no_log: true` (env templates also `diff: false`). Every task declares `become`
itself; includes use `apply: {become: ...}`.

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

`contextshield project-create` runs via `systemd-run` as the `contextunity`
user, loading `shield_master_key` with `LoadCredentialEncrypted` from the
Shield service's credential store; the play fails first unless that file is
root-owned `0600`.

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
| `common` | all | Base packages, timezone, NTP, user creation, ufw rules |
| `uv` | app hosts | UV Python package manager |
| `postgres` | cu-data | PostgreSQL 16 + extensions (pgvector, pg_trgm) |
| `redis` | cu-infra | Redis 7 with tuned settings |
| `temporal` | cu-infra | Temporal CLI (pinned `temporal_cli_version`, checksum-verified) running `server start-dev` on `temporal_bind_ip` |
| `contextunity` | app hosts | Rsync Core and service code to `/opt/contextunity/<svc>/`, install locked deps |
| `cu_service` | app hosts | Deploy .env, YAML config, systemd units, TLS certs |

## Inter-Service Connections (.env)

The `cu_service` role generates `.env` and `<svc>.yml` files with correct host addresses:

| Service | Connects To |
|---------|------------|
| Brain | PostgreSQL, Redis |
| Router | **Brain**, Redis, optional C0 OTLP endpoint |
| Worker | **Brain**, **Router**, Temporal, Redis, optional C0 S3-compatible artifact archive |
| Forge | **Brain**, **Router**, **Shield**, Redis |
| Shield | (standalone, Redis optional) |

All `.env` files are deployed to `<svc_install_dir>/.env` with mode `0600`.
YAML config files are deployed to `<svc_install_dir>/<svc>.yml` (service CWD) with mode `0640`.

## Database Layout

| Database | Host | Users |
|----------|------|-------|
| `contextunity` | cu-data (:5432) | Brain |
| `temporal` | cu-data (:5432) | Temporal Server |
| `temporal_visibility` | cu-data (:5432) | Temporal Server |

## Redis Layout

All services share **one Redis instance** on `cu-infra:6379` (DB 0) with isolated key prefixes.
Redis binds to loopback and the `cu-infra` private inventory address with
`protected-mode yes`. The firewall allows TCP 6379 only from the IP addresses
of hosts in `cu_app`; it removes the old unrestricted rule after adding those
specific rules. Before a data-role rollout, verify that the inventory addresses
match the source IPs that the app hosts use to reach `cu-infra`.

| Service | Prefix | Purpose |
|---------|--------|---------|
| Brain | `emb:{sha256}` | Embedding cache (semantic) |
| Router | `checkpoint:dispatcher:{id}` | LangGraph checkpoints |
| Router | `rl:{identifier}` | LLM rate limiter |
| Router | `query:{tenant}:{hash}` | Query cache |
| Router | `session:{tenant}:{id}` | Session memory |
| Shield | `contextunity:revoked:{...}` | Token revocation list |

## Temporal and Internal Firewall

| Variable (`group_vars/all/vars.yml`) | Default | Effect |
|---|---|---|
| `temporal_cli_version` | `1.3.0` | Temporal CLI release downloaded from GitHub and verified against the release `checksums.txt` (override with `temporal_cli_sha256`). |
| `temporal_bind_ip` | `{{ ansible_host }}` | Interface for the Temporal frontend (`:7233`); the role waits for and creates the `default` namespace on this address. Never `0.0.0.0`. |

The `common` role restricts internal ports with explicit per-host ufw rules and
then deletes the unrestricted rule:

- TCP 7233 (Temporal) only from `cu_app` hosts.
- TCP 5432 (PostgreSQL) only from `cu_app` and `cu_data` hosts, excluding the
  PostgreSQL host itself.

Each listed client must have an IPv4 `ansible_host`; the play fails otherwise.

> [!WARNING]
> Known limitation: the `temporal` unit runs `temporal server start-dev` with
> `--db-filename ""` and no TLS. The frontend authenticates no client, so any
> host allowed by the ufw rule can start or signal workflows, and start-dev
> keeps workflow state in memory rather than in the `temporal` PostgreSQL
> databases. Worker supports `TEMPORAL_TLS_*` client settings, but this role
> does not configure a TLS-terminating Temporal server.

---

## OTLP Observability (Router)

Brain's terminal Execution Trace remains required for every graph outcome.
External export defaults to `disabled`; an operator may define a C0
`ExporterProfile` with an HTTPS OTLP endpoint, credential environment reference,
project allowlist, redaction ceiling, and bounded queue/retry settings. Projects
can select only the profile id and may narrow sampling/content policy.

There is no Python vendor callback or SDK dependency. Rollback sets project
`observability.tracing.transport: disabled` and does not affect Brain Trace,
protected model-I/O artifacts, or UDB evidence. Store OTLP and object-store
credentials in Vault/systemd credentials used by service C0 configuration, never
in a project manifest.

---

## gRPC TLS (mTLS)

TLS is **enabled by default** in this inventory (`grpc_tls_enabled: true` in
`inventory/group_vars/all/vars.yml`); the service templates then write the
`tls_*` keys into each `<svc>.yml`. The service-level default without this
inventory is TLS off (`GRPC_TLS_ENABLED=false`). The complete local `.env`
fallback block is documented in `../.env.services.example`; production
deployments should still source secrets from systemd credentials / Ansible
Vault, not plaintext env files.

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
forge.crt, forge.key, client.crt, client.key
```

Each host deploys its own gRPC client certificate: sign one per inventory host
with the same CA and store it as `clients/<inventory_hostname>.crt` and
`clients/<inventory_hostname>.key` in that directory (for example
`clients/cu-brain.crt`). The generic `client.crt`/`client.key` is not deployed,
and a host without its own pair fails the TLS task.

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
ssh cu-brain journalctl -u contextunity-brain --no-pager -n 5

ssh cu-brain ls -la /opt/contextunity/brain/certs/
# Should have: ca.crt, brain.crt, brain.key, client.crt, client.key
```

### Emergency TLS Disable

```yaml
# inventory/group_vars/all/vars.yml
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
ssh cu-forge     # Forge dashboard
ssh cu-shield    # Shield service
```

## Troubleshooting

### Containers unreachable
```bash
# Check SSH key
ssh-add -l
# Should show contextunity key

# Test direct connection
ssh -i <ssh-key> cu-deploy@<host>
```

### Service won't start
```bash
ssh cu-brain journalctl -u contextunity-brain -n 50 --no-pager
```

### Check where services are installed
```bash
ssh cu-brain ls -la /opt/contextunity/brain/
ssh cu-router ls -la /opt/contextunity/router/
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
