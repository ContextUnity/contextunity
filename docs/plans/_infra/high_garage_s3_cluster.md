# Garage S3 Cluster — Self-Hosted Object Storage
**Initiative**: Infrastructure / `docs/plans/_infra/`
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal

### What
Deploy a self-hosted [Garage](https://garagehq.deuxfleurs.fr/) S3-compatible distributed object storage cluster as part of the ContextUnity infrastructure layer. Garage is a lightweight, open-source S3 implementation designed for self-hosting.

### Why
- **Data sovereignty**: All platform data stays on-premises. Critical for regulated workloads and tenant isolation.
- **Zero vendor dependency**: Eliminates reliance on external S3 providers for core infrastructure (backups, media, exports).
- **Cost**: Runs on existing infrastructure with zero per-request or egress fees.
- **Unified storage layer**: Single S3-compatible endpoint for all platform services — database backups, media assets, vector exports, knowledge snapshots, model artifacts.

### Consumers

| Service | Purpose | Est. Size |
|---------|---------|-----------|
| Brain | Knowledge graph snapshots, vector store exports | ~2-5 GB |
| Platform DB backups | Automated pg_dump with 7/4/12 retention | ~5-10 GB |
| Project media | Product images, document uploads, reports | ~5-10 GB |
| Worker | Temporal workflow artifacts, intermediate results | ~1 GB |

**Total estimated**: ~15-30 GB active, growing ~2 GB/month.

## 2. Boundaries & Invariants

- **Follows existing infra patterns**: Provisioned via Pulumi, configured via Ansible, runs natively under systemd. No Docker.
- **S3 API compatibility**: All consumers use standard `boto3` — Garage must be a drop-in replacement (change endpoint URL only).
- **Internal network only**: S3 API is exposed only on the internal network. No public endpoints.
- **Replication**: 3 nodes with `replication_factor = 3` across separate zones for data durability.

## 3. Architecture

### Cluster Topology

```
┌─────────────────────────────────────────────────┐
│  Infrastructure                                  │
│                                                  │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐│
│  │ garage-1     │ │ garage-2     │ │ garage-3     ││
│  │ zone=z1      │ │ zone=z2      │ │ zone=z3      ││
│  │              │ │              │ │              ││
│  │ :3900 S3 API │ │ :3900 S3 API │ │ :3900 S3 API ││
│  │ :3901 RPC    │ │ :3901 RPC    │ │ :3901 RPC    ││
│  │ :3903 Admin  │ │ :3903 Admin  │ │ :3903 Admin  ││
│  └─────────────┘ └─────────────┘ └─────────────┘│
│                                                  │
│  Consumers → s3.cu.local:3900 (any node / DNS RR)│
└─────────────────────────────────────────────────┘
```

### Resource Budget (per node)

| Resource | Value |
|----------|-------|
| vCPU | 1 |
| RAM | 1 GB |
| Disk | 50 GB |
| **Total (3 nodes)** | **3 vCPU, 3 GB RAM, 150 GB disk (~50 GB usable @ replication=3)** |

### Garage Configuration

```toml
# /etc/garage.toml (per node)
metadata_dir = "/var/lib/garage/meta"
data_dir = "/var/lib/garage/data"
db_engine = "lmdb"

replication_factor = 3

rpc_bind_addr = "[::]:3901"
rpc_public_addr = "<node_ip>:3901"
rpc_secret = "<shared-32-byte-hex>"

[s3_api]
s3_region = "garage"
api_bind_addr = "[::]:3900"
root_domain = ".s3.garage.cu.local"

[s3_web]
bind_addr = "[::]:3902"
root_domain = ".web.garage.cu.local"
index = "index.html"

[admin]
api_bind_addr = "[::]:3903"
admin_token = "<generated>"
metrics_token = "<generated>"
```

### Ports

| Port | Protocol | Purpose |
|------|----------|---------|
| 3900 | HTTP | S3 API (consumer-facing) |
| 3901 | TCP | Inter-node RPC (cluster mesh) |
| 3902 | HTTP | S3 web endpoint (optional) |
| 3903 | HTTP | Admin API + Prometheus metrics |

## 4. Execution Steps (Embedded ToDo)

### Phase 1: Provision Nodes

- [ ] **Add 3 Garage nodes to Pulumi config** — 1 core, 1 GB RAM, 50 GB disk each, role `data`, service `garage`
- [ ] **Run provisioning** to create nodes
- [ ] **Verify SSH connectivity** to all 3 nodes

### Phase 2: Create Ansible Role `garage`

Location: `infrastructure/ansible/roles/garage/`

- [ ] **`tasks/main.yml`** — Core installation:
  - Download Garage binary (latest stable, amd64)
  - Create `garage` system user
  - Create directories: `/var/lib/garage/{meta,data}`
  - Deploy `garage.toml` from template
  - Deploy `garage.service` systemd unit
  - Enable and start service
- [ ] **`templates/garage.toml.j2`** — Templated config with per-node `rpc_public_addr`
- [ ] **`templates/garage.service.j2`** — systemd unit (Type=simple, User=garage)
- [ ] **`handlers/main.yml`** — restart/reload handlers
- [ ] **`defaults/main.yml`** — `garage_version`, default ports, `db_engine`

Secrets (`rpc_secret`, `admin_token`, `metrics_token`) stored in Ansible vault.

### Phase 3: Bootstrap Cluster

- [ ] **Create playbook** `playbooks/garage.yml` targeting garage hosts
- [ ] **Deploy to all 3 nodes**
- [ ] **Connect nodes** via `garage node connect` (from any node to the other two)
- [ ] **Verify cluster**: `garage status` shows all 3 nodes
- [ ] **Define layout** — assign each node to a separate zone, set capacity:
  ```bash
  garage layout assign <id> -z z1 -c 50GB -t node-1
  garage layout assign <id> -z z2 -c 50GB -t node-2
  garage layout assign <id> -z z3 -c 50GB -t node-3
  garage layout apply --version 1
  ```

### Phase 4: Create Buckets & Service Keys

- [ ] **Create service API key**: `garage key create cu-platform-svc`
- [ ] **Create initial buckets**:
  ```bash
  garage bucket create platform-backups
  garage bucket create platform-media
  garage bucket create brain-snapshots
  ```
- [ ] **Grant read/write to service key** on all buckets
- [ ] **Store key ID + secret** in Ansible vault for consumer distribution

### Phase 5: Consumer Integration

- [ ] **Define shared env variables** for all consumers:
  ```
  S3_ENDPOINT_URL=http://s3.cu.local:3900
  S3_ACCESS_KEY_ID=<garage-key-id>
  S3_SECRET_ACCESS_KEY=<garage-key-secret>
  S3_REGION=garage
  ```
- [ ] **Update platform Ansible env templates** to inject S3 credentials
- [ ] **Verify boto3 compatibility** — Garage requires path-style addressing:
  ```python
  from botocore.config import Config
  s3_config = Config(s3={"addressing_style": "path"})
  ```
- [ ] **Run end-to-end test**: upload + download + delete via boto3

### Phase 6: DNS & Monitoring

- [ ] **Configure internal DNS** — `s3.cu.local` → round-robin across all 3 node IPs (or pick a single entry node)
- [ ] **Add Prometheus scrape** — `:3903/metrics` with `metrics_token` auth
- [ ] **Verify replication** — upload file, confirm replicas via `garage stats`

### Phase 7: Documentation

- [ ] Update `infrastructure/README.md` with Garage architecture section
- [ ] Add operational runbook: node failure recovery, capacity expansion, key rotation
- [ ] Update consumer deployment docs to reference S3 env variables

## 5. User Review Required

> [!IMPORTANT]
> **Disk sizing**: 50 GB per node (150 GB raw, ~50 GB usable after 3× replication). Current estimated usage is ~30 GB. Sufficient for now with room to grow. Nodes can be resized later if needed.

> [!WARNING]
> **Single-site replication**: If all 3 nodes run on the same physical infrastructure, replication protects against node/data corruption but NOT host-level failures. For disaster recovery, consider a hybrid approach — Garage as primary, with periodic offsite sync (rclone to an external S3 provider) for critical buckets like `platform-backups`.

> [!NOTE]
> **Migration is non-disruptive**: Consumers switch by changing the S3 endpoint URL. The boto3 API contract is identical. Both external and self-hosted endpoints can run in parallel during migration.
