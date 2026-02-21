---
title: "Mutual TLS (mTLS) Transport Security"
description: "How internal gRPC microservices lock down communication channels via mTLS."
---

While `ContextShield` provides Application-Layer and Request-Level token constraints (Layer 1 and 2), ContextUnity hardens internal connectivity leveraging implicit **Mutual Transport Layer Security (mTLS)** for Layer 3 security.

Whenever the `ContextRouter`, `ContextBrain`, or internal components communicate, their transactions happen strictly over isolated encrypted pathways using explicit cryptographically signed Client/Server certificates.

## Architecture

This prevents lateral movement from within the deployment infrastructure. If an attacker breaches the internal private network (`192.168.x.x`), sniffing packets is impossible without explicit hardware access to the `Internal CA`.

```mermaid
graph TD;
    External_Project-->|mTLS client cert|ContextRouter(gRPC :50051);
    ContextRouter-->|mTLS client cert|ContextBrain(gRPC :50052);
```

## Internal Certificate Structure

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
```

All microservices within ContextUnity default to the internal standard TLS-aware factory `contextcore.grpc_utils.create_channel()`. Based on the `GRPC_TLS_ENABLED=true` environment flag, this abstraction automatically parses the designated root chain certificates alongside dedicated Private Keys:

```bash
# Deployed dynamically via Ansible configs
GRPC_TLS_ENABLED=true
GRPC_CA_CERT=/etc/contextunity/certs/ca.pem
GRPC_SERVER_CERT=/etc/contextunity/certs/router/server.pem
GRPC_SERVER_KEY=/etc/contextunity/certs/router/server.key
```

When connecting to an explicitly validated `ContextRouter.local` instance, no traffic leaves the Node Environment unencrypted. Any incoming API ping without a validated matching root signature is immediately severed at the TLS handshake level, dropping malicious payloads before evaluating any API authentication token.
