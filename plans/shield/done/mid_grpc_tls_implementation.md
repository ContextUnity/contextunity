# gRPC TLS Implementation Plan

> **Status**: DONE
> **Created**: 2026-02-16
> **Updated**: 2026-04-02
> **Scope**: Shield → all services (Brain, Router, Worker, View, Shield, Zero)
> **Note**: Fully implemented in `contextcore/grpc_utils.py` and `infrastructure/ansible/roles/cu_service/tasks/tls.yml`.
> **Depends on**: `unity/high_idempotent_deploy_lxc_vps.md` (Ansible roles)

---

## 0. Why mTLS (Mutual TLS)?

**Wait, don't we already have TLS in Ansible via Nginx?**
Yes, but the existing TLS in our staging deployment is **Reverse Proxy (Web) TLS**. Nginx terminates HTTPS traffic coming from the outside world (e.g. browsers talking to the ContextView UI or ContextMed Django app). 

**The Gap**: Internal microservices (Django `views.py` → `ContextRouter` → `ContextBrain`) communicate directly over internal ports (e.g., `50051`, `50052`) using gRPC, completely bypassing Nginx. 

Current state: all internal gRPC channels use `grpc.insecure_channel()`. This means:
- Internal data in transit is **plaintext HTTP/2** — readable by any network observer inside the LAN/VPS.
- For CONTEXTMED (medical data): SQL results with patient names, diagnoses, tariffs go unencrypted between containers/VMs.
- No mutual authentication — any process that can reach port `50051` can call `ContextRouter` RPCs.

**mTLS solves this** by natively baking encryption and two-way authentication directly into the gRPC connection, securing the *internal* backend network.

For **localhost-only** deployments (all services on one machine): risk is low.
For **cross-host** deployments (LXC → LXC, VPS → VPS): risk is **critical**.

---

## 1. Architecture

### 1.1 mTLS (Mutual TLS)

Both client and server authenticate each other via certificates:

```
┌─────────────────┐       mTLS         ┌─────────────────┐
│   CONTEXTMED Django    │ ─────────────────→ │  ContextRouter   │
│   (client cert)  │ ←───────────────── │  (server cert)   │
└─────────────────┘                     └─────────────────┘
                                              │ mTLS
                                              ▼
                                        ┌─────────────────┐
                                        │  ContextBrain    │
                                        │  (server cert)   │
                                        └─────────────────┘
```

### 1.2 Certificate Hierarchy

```
Private CA (self-signed, generated once)
├── ca.crt                    # Root CA certificate (distributed to all services)
├── ca.key                    # Root CA private key (KEPT SECURE — Ansible Vault)
│
├── brain.crt + brain.key     # Server cert for Brain
├── router.crt + router.key   # Server cert for Router
├── shield.crt + shield.key   # Server cert for Shield
├── worker.crt + worker.key   # Server cert for Worker
├── view.crt + view.key       # Server + client cert for View
├── zero.crt + zero.key       # Server cert for Zero
│
└── client.crt + client.key   # Generic client cert (for projects like CONTEXTMED)
```

### 1.3 SAN (Subject Alternative Names)

Each certificate must include SANs for both hostname and IP:

```
brain.crt:  CN=contextbrain, SAN=DNS:brain,DNS:localhost,IP:127.0.0.1,IP:10.0.0.5
router.crt: CN=contextrouter, SAN=DNS:router,DNS:localhost,IP:127.0.0.1,IP:10.0.0.5
```

---

## 2. Certificate Generation

### 2.1 Script: `infrastructure/scripts/generate-certs.sh`

```bash
#!/bin/bash
# Generate self-signed CA + service certificates for ContextUnity mTLS
set -euo pipefail

CERT_DIR="${1:-./certs}"
VALIDITY_DAYS="${2:-365}"
CA_SUBJECT="/C=UA/ST=Kyiv/O=ContextUnity/CN=ContextUnity CA"

mkdir -p "$CERT_DIR"

# 1. Generate CA
openssl genrsa -out "$CERT_DIR/ca.key" 4096
openssl req -x509 -new -nodes \
    -key "$CERT_DIR/ca.key" \
    -sha256 -days "$VALIDITY_DAYS" \
    -subj "$CA_SUBJECT" \
    -out "$CERT_DIR/ca.crt"

# 2. Generate service certificates
SERVICES=("brain" "router" "shield" "worker" "view" "zero" "client")
for SVC in "${SERVICES[@]}"; do
    openssl genrsa -out "$CERT_DIR/$SVC.key" 2048

    # Create CSR with SANs
    cat > "$CERT_DIR/$SVC.cnf" <<EOF
[req]
default_bits = 2048
prompt = no
distinguished_name = dn
req_extensions = v3_req

[dn]
CN = context${SVC}

[v3_req]
subjectAltName = @alt_names

[alt_names]
DNS.1 = ${SVC}
DNS.2 = context${SVC}
DNS.3 = localhost
IP.1 = 127.0.0.1
EOF

    openssl req -new \
        -key "$CERT_DIR/$SVC.key" \
        -config "$CERT_DIR/$SVC.cnf" \
        -out "$CERT_DIR/$SVC.csr"

    openssl x509 -req \
        -in "$CERT_DIR/$SVC.csr" \
        -CA "$CERT_DIR/ca.crt" \
        -CAkey "$CERT_DIR/ca.key" \
        -CAcreateserial \
        -days "$VALIDITY_DAYS" \
        -sha256 \
        -extensions v3_req \
        -extfile "$CERT_DIR/$SVC.cnf" \
        -out "$CERT_DIR/$SVC.crt"

    # Cleanup CSR and config
    rm -f "$CERT_DIR/$SVC.csr" "$CERT_DIR/$SVC.cnf"
done

echo "✅ Certificates generated in $CERT_DIR"
echo "⚠️  Encrypt ca.key with ansible-vault before committing!"
```

### 2.2 Ansible Vault for CA Key

```bash
# Encrypt the CA private key
ansible-vault encrypt infrastructure/certs/ca.key

# Store cert files in Ansible role
# infrastructure/ansible/roles/tls/files/
# ├── ca.crt          (plaintext — public)
# ├── ca.key          (vault-encrypted)
# └── ...
```

---

## 3. Ansible Role: `tls`

### 3.1 Structure

```
roles/tls/
├── tasks/
│   └── main.yml
├── files/
│   └── ca.crt              # Public CA cert
├── templates/
│   └── openssl.cnf.j2      # Dynamic SAN config
├── handlers/
│   └── main.yml
└── defaults/
    └── main.yml
```

### 3.2 Tasks

```yaml
# roles/tls/tasks/main.yml
---
- name: Create TLS directory
  file:
    path: /opt/contextunity/certs
    state: directory
    owner: contextunity
    group: contextunity
    mode: "0750"

- name: Deploy CA certificate
  copy:
    src: ca.crt
    dest: /opt/contextunity/certs/ca.crt
    owner: contextunity
    mode: "0644"

- name: Deploy service certificate
  copy:
    content: "{{ lookup('file', 'certs/' + tls_service_name + '.crt') }}"
    dest: "/opt/contextunity/certs/{{ tls_service_name }}.crt"
    owner: contextunity
    mode: "0644"
  notify: restart {{ tls_service_name }}

- name: Deploy service private key
  copy:
    content: "{{ lookup('file', 'certs/' + tls_service_name + '.key') }}"
    dest: "/opt/contextunity/certs/{{ tls_service_name }}.key"
    owner: contextunity
    mode: "0600"
  no_log: true
  notify: restart {{ tls_service_name }}

- name: Deploy client certificate (for outbound gRPC calls)
  copy:
    content: "{{ lookup('file', 'certs/client.crt') }}"
    dest: /opt/contextunity/certs/client.crt
    owner: contextunity
    mode: "0644"

- name: Deploy client key
  copy:
    content: "{{ lookup('file', 'certs/client.key') }}"
    dest: /opt/contextunity/certs/client.key
    owner: contextunity
    mode: "0600"
  no_log: true
```

### 3.3 Environment Variables

Add to each service's `.env.j2` template:

```ini
# TLS Configuration
GRPC_TLS_ENABLED={{ grpc_tls_enabled | default('false') }}
GRPC_TLS_CA_CERT=/opt/contextunity/certs/ca.crt
GRPC_TLS_SERVER_CERT=/opt/contextunity/certs/{{ service_name }}.crt
GRPC_TLS_SERVER_KEY=/opt/contextunity/certs/{{ service_name }}.key
GRPC_TLS_CLIENT_CERT=/opt/contextunity/certs/client.crt
GRPC_TLS_CLIENT_KEY=/opt/contextunity/certs/client.key
```

---

## 4. Code Changes Required

### 4.1 ContextCore: TLS Channel Factory

Add to `contextcore/grpc_utils.py` (or `sdk/channels.py`):

```python
"""TLS-aware gRPC channel and server credential factories."""
from __future__ import annotations

import os
from pathlib import Path

import grpc
import grpc.aio

__all__ = [
    "create_channel",
    "create_server_credentials",
    "tls_enabled",
]


def tls_enabled() -> bool:
    """Check if TLS is configured via environment."""
    return os.getenv("GRPC_TLS_ENABLED", "false").lower() in ("true", "1", "yes")


def _read_file(path: str) -> bytes:
    """Read a file as bytes, raising clear error on failure."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"TLS file not found: {path}")
    return p.read_bytes()


def create_channel(target: str) -> grpc.aio.Channel:
    """Create a gRPC channel — TLS if configured, insecure otherwise.

    Reads GRPC_TLS_CA_CERT, GRPC_TLS_CLIENT_CERT, GRPC_TLS_CLIENT_KEY
    from environment for mTLS.
    """
    if not tls_enabled():
        return grpc.aio.insecure_channel(target)

    ca_cert = _read_file(os.environ["GRPC_TLS_CA_CERT"])

    # mTLS: provide client cert/key for mutual authentication
    client_cert_path = os.getenv("GRPC_TLS_CLIENT_CERT")
    client_key_path = os.getenv("GRPC_TLS_CLIENT_KEY")

    if client_cert_path and client_key_path:
        client_cert = _read_file(client_cert_path)
        client_key = _read_file(client_key_path)
        credentials = grpc.ssl_channel_credentials(
            root_certificates=ca_cert,
            private_key=client_key,
            certificate_chain=client_cert,
        )
    else:
        credentials = grpc.ssl_channel_credentials(
            root_certificates=ca_cert,
        )

    return grpc.aio.secure_channel(target, credentials)


def create_server_credentials() -> grpc.ServerCredentials | None:
    """Create server TLS credentials from environment.

    Returns None if TLS is not enabled (caller should use add_insecure_port).
    """
    if not tls_enabled():
        return None

    ca_cert = _read_file(os.environ["GRPC_TLS_CA_CERT"])
    server_cert = _read_file(os.environ["GRPC_TLS_SERVER_CERT"])
    server_key = _read_file(os.environ["GRPC_TLS_SERVER_KEY"])

    return grpc.ssl_server_credentials(
        [(server_key, server_cert)],
        root_certificates=ca_cert,
        require_client_auth=True,  # mTLS — reject unauthenticated clients
    )
```

### 4.2 Service Side: Server Binding

Each service's `serve()` function must be updated:

```python
# Before (all services):
server.add_insecure_port(f"[::]:{port}")

# After:
from contextcore.grpc_utils import create_server_credentials

credentials = create_server_credentials()
if credentials:
    server.add_secure_port(f"[::]:{port}", credentials)
    logger.info("gRPC server started with TLS on port %d", port)
else:
    server.add_insecure_port(f"[::]:{port}")
    logger.info("gRPC server started (insecure) on port %d", port)
```

Services to update:
- [x] `contextbrain serve()`
- [x] `contextrouter serve()`
- [x] `contextshield serve()`
- [x] `contextzero serve()`
- [x] `contextworker serve()`

### 4.3 Client Side: Channel Creation

All `grpc.insecure_channel()` calls must be replaced:

```python
# Before:
channel = grpc.insecure_channel(router_url)

# After:
from contextcore.grpc_utils import create_channel
channel = create_channel(router_url)  # Async channel
# or for sync:
channel = create_channel_sync(router_url)
```

Files to update:
- `contextmed/src/chat/views.py` — `_call_router()`
- `contextmed/src/chat/agent.py` — `_sql_executor()`
- `contextmed/src/register_router.py` — Shield + Router channels
- `contextcore/sdk/__init__.py` — `BrainClient`, `WorkerClient`
- `contextrouter/cortex/runners/` — dispatcher/chat runners

### 4.4 Sync Channel Variant

```python
def create_channel_sync(target: str) -> grpc.Channel:
    """Synchronous version of create_channel."""
    if not tls_enabled():
        return grpc.insecure_channel(target)
    # ... same logic as create_channel but using grpc.secure_channel
```

---

## 5. Certificate Rotation

### 5.1 Rotation Workflow

```bash
# 1. Generate new certs (keep same CA)
./infrastructure/scripts/generate-certs.sh ./new-certs 365

# 2. Deploy via Ansible
ansible-playbook playbooks/deploy.yml --tags tls -e cert_dir=./new-certs

# 3. Services restart automatically (handler-based)
# Ansible handlers detect cert file changes → restart service
```

### 5.2 Zero-Downtime Rotation

For zero-downtime, use rolling restart:

```yaml
# playbooks/rotate-tls.yml
---
- hosts: contextunity
  serial: 1  # One host at a time
  roles:
    - role: tls
      vars:
        tls_cert_dir: "{{ new_cert_dir }}"
  post_tasks:
    - name: Wait for service to be healthy
      wait_for:
        port: "{{ grpc_port }}"
        timeout: 30
```

### 5.3 Monitoring

- Log certificate expiry dates on service startup
- Alert when certificate expires in < 30 days
- Log TLS handshake failures as security events

---

## 6. Operational Fallback

### 6.1 Emergency: Disable TLS

If TLS causes issues in production:

```bash
# Set GRPC_TLS_ENABLED=false in group_vars and redeploy
ansible-playbook playbooks/deploy.yml -e grpc_tls_enabled=false
```

Services fall back to insecure channels automatically.

### 6.2 Development

TLS is **OFF by default** (requires `GRPC_TLS_ENABLED=true`). Development workflow is unchanged.

---

## 7. Implementation Checklist

### Phase 1: Foundation (1 day)
- [x] Create `contextcore/grpc_utils.py` with `create_channel()` and `create_server_credentials()`
- [x] Add to `contextcore/__init__.py` exports
- [x] Unit tests for TLS channel factory
- [x] Create `infrastructure/scripts/generate-certs.sh`

### Phase 2: Ansible Role (1 day)
- [x] Create `roles/tls/` with tasks, templates, handlers
- [x] Add `grpc_tls_enabled` to `group_vars/all.yml`
- [x] Add cert deployment to each service's role (brain, router, etc.)
- [x] Test Ansible deployment with TLS enabled

### Phase 3: Service Integration (2 days)
- [x] Update Brain `serve()` to use `create_server_credentials()`
- [x] Update Router `serve()` to use `create_server_credentials()`
- [x] Update Shield `serve()` to use `create_server_credentials()`
- [x] Update Worker `serve()` to use `create_server_credentials()`
- [x] Update Zero `serve()` to use `create_server_credentials()`
- [x] Update all `BrainClient` usage to use `create_channel()`
- [x] Update CONTEXTMED views.py and agent.py channel creation
- [x] Update register_router.py channel creation

### Phase 4: Testing & Monitoring (1 day)
- [x] End-to-end test: full stack with TLS enabled
- [x] Test certificate rotation with zero downtime
- [x] Add cert expiry logging on startup
- [x] Verify TLS fallback (disable → insecure works)

---

## 8. Definition of Done

- [x] All gRPC channels support TLS via environment toggle
- [x] `GRPC_TLS_ENABLED=false` (default) preserves current behavior
- [x] `GRPC_TLS_ENABLED=true` activates mTLS for all channels
- [x] Certificate generation is scripted and repeatable
- [x] Ansible role deploys certs and restarts services
- [x] Certificate rotation requires no code changes
- [x] Failed TLS handshakes are logged
- [x] Development workflow is unaffected (TLS off by default)

---

## 9. Related Plans

| Plan | Relation |
|------|----------|
| `shield/done/mid_grpc_tls_security.md` | **Supersedes** — this plan expands that stub |
| `shield/high_secrets_vault_and_encryption.md` | **Adjacent** — CA key stored via Shield |
| `unity/high_idempotent_deploy_lxc_vps.md` | **Parent** — Ansible infrastructure |
| `unity/high_deployment_orchestration.md` | **Adjacent** — K8s secrets integration |
