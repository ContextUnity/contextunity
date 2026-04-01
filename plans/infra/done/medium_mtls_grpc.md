# mTLS for Internal gRPC Services

## Status: ✅ DONE (deployed 2026-02-19)
## Priority: MEDIUM (all services on private network 192.168.77.x)

> **Summary of deployment:**
> - `grpc_tls_enabled: true` в `infrastructure/ansible/inventory/group_vars/all/vars.yml`
> - `roles/cu_service/tasks/tls.yml` — deploys CA, service cert, client cert per service
> - All services use `create_channel()` / `create_channel_sync()` (TLS-aware)
> - All servers use `create_server_credentials()` toggle
> - CONTEXTMED: `grpc_tls_enabled: true` у `contextmed/deploy/ansible/inventory/hosts.yml`
>
> Tracked in: `plans/security/SECURITY_MITIGATION_MASTER_PLAN.md` (L4 — Transport layer ✅)
> Verification audit: `plans/router/high_secure_tool_enforcement.md` § "Audit Findings (2026-02-19)"

## Overview

Mutual TLS (mTLS) adds transport-layer encryption and authentication
between ContextUnity gRPC services. This is Layer 3 of the security
architecture:

| Layer | Mechanism       | Status |
|-------|----------------|--------|
| 1     | Application     | ✅ SecureTool + tenant binding |
| 2     | Database        | ✅ PostgreSQL RLS |
| 3     | Transport       | ⏳ mTLS (this plan) |

## Architecture

```
  CONTEXTMED (Project)
    │
    │  mTLS (client cert)
    ▼
  ContextRouter (gRPC :50051)
    │
    │  mTLS (client cert)
    ▼
  ContextBrain (gRPC :50052)
```

## Certificate Structure

```
/etc/contextunity/certs/
├── ca.pem                   # Internal CA certificate
├── router/
│   ├── server.pem           # Router server certificate
│   ├── server.key           # Router server private key
│   └── client.pem           # Router client cert (for Brain calls)
├── brain/
│   ├── server.pem           # Brain server certificate
│   └── server.key           # Brain server private key
└── projects/
    └── contextmed/
        ├── client.pem       # CONTEXTMED client certificate
        └── client.key       # CONTEXTMED client private key
```

## Implementation Steps

### 1. Generate Internal CA (one-time)
```bash
# On deploy machine
openssl req -x509 -newkey rsa:4096 -sha256 -days 3650 \
  -nodes -keyout ca.key -out ca.pem \
  -subj "/CN=ContextUnity Internal CA"
```

### 2. Generate Service Certificates
```bash
# For each service (router, brain)
openssl req -newkey rsa:2048 -nodes \
  -keyout server.key -out server.csr \
  -subj "/CN=contextrouter.local"

openssl x509 -req -sha256 -days 365 \
  -CA ca.pem -CAkey ca.key -CAcreateserial \
  -in server.csr -out server.pem
```

### 3. ContextCore gRPC Changes
```python
# In contextcore/grpc_utils.py — add mTLS support

def create_secure_channel(
    target: str,
    *,
    ca_cert_path: str = "/etc/contextunity/certs/ca.pem",
    client_cert_path: str | None = None,
    client_key_path: str | None = None,
) -> grpc.Channel:
    """Create mTLS-authenticated gRPC channel."""
    ca_cert = Path(ca_cert_path).read_bytes()

    if client_cert_path and client_key_path:
        client_cert = Path(client_cert_path).read_bytes()
        client_key = Path(client_key_path).read_bytes()
        credentials = grpc.ssl_channel_credentials(
            root_certificates=ca_cert,
            private_key=client_key,
            certificate_chain=client_cert,
        )
    else:
        credentials = grpc.ssl_channel_credentials(
            root_certificates=ca_cert,
        )

    return grpc.secure_channel(target, credentials)
```

### 4. Ansible Role
```yaml
# roles/mtls/tasks/main.yml
- name: Create certs directory
  file:
    path: "/etc/contextunity/certs/{{ service_name }}"
    state: directory
    mode: "0700"
    owner: "{{ service_user }}"

- name: Deploy CA certificate
  copy:
    src: "certs/ca.pem"
    dest: "/etc/contextunity/certs/ca.pem"
    mode: "0644"

- name: Deploy service certificate
  copy:
    src: "certs/{{ service_name }}/server.pem"
    dest: "/etc/contextunity/certs/{{ service_name }}/server.pem"
    mode: "0644"

- name: Deploy service key
  copy:
    src: "certs/{{ service_name }}/server.key"
    dest: "/etc/contextunity/certs/{{ service_name }}/server.key"
    mode: "0600"
    owner: "{{ service_user }}"
```

### 5. Environment Variables
```bash
# .env additions for each service
GRPC_TLS_ENABLED=true
GRPC_CA_CERT=/etc/contextunity/certs/ca.pem
GRPC_SERVER_CERT=/etc/contextunity/certs/router/server.pem
GRPC_SERVER_KEY=/etc/contextunity/certs/router/server.key
GRPC_CLIENT_CERT=/etc/contextunity/certs/router/client.pem
GRPC_CLIENT_KEY=/etc/contextunity/certs/router/client.key
```

## Risk Assessment

- **Current risk: LOW** — all services run on private network (192.168.77.x)
- **Benefit**: Prevents eavesdropping if network is compromised
- **Complexity**: Medium — requires cert rotation procedures
- **Priority**: Implement after Brain RLS is verified in production

## Prerequisites
- [ ] All services using `contextcore.grpc_utils.create_channel_sync()`
- [ ] Cert generation scripts in deploy repo
- [ ] Ansible role for cert distribution
- [ ] Cert rotation procedure documented
