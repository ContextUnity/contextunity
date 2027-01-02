---
id: BKL-SHIELD-004
title: "Shield mTLS per-service RPC allowlist and decrypt anomaly alerting"
doc_type: backlog
status: planned
services:
  - shield
  - core
kind: deferred
priority: medium
problem: "Transport-level mTLS is already implemented in Core grpc_utils.py, but Shield does not yet extract client certificate CNs to enforce per-service RPC allowlists or emit anomaly alerts on suspicious decrypt volume / tenant scanning."
trigger: "Promote for multi-service production hardening after Shield core (S-001..S-201) lands."
depends_on:
  - S-201
owners:
  - packages/core/src/contextunity/core/grpc_utils.py
  - services/shield/src/contextunity/shield/service/interceptors.py
  - services/shield/src/contextunity/shield/audit.py
---

# Shield mTLS per-service RPC allowlist and decrypt anomaly alerting

## Baseline already in code

Core owns gRPC TLS and mutual TLS for all services: [`create_server_credentials`](../../../../packages/core/src/contextunity/core/grpc_utils.py) requires a client certificate when `GRPC_TLS_REQUIRE_CLIENT_AUTH=true`, and `create_channel` presents the configured one.

## Remaining hardening layers

1. **`ServiceIdentityInterceptor`**: extract peer certificate CN/SAN from the mTLS handshake, map to service identity (`router`, `worker`, `forge`, `brain`), and enforce a per-service RPC allowlist stacked on top of `ContextToken` permissions.
2. **Environment isolation verification**: guarantee `SHIELD_MASTER_KEY` never exists in non-Shield service containers.
3. **Audit anomaly alerting**: emit high/critical alerts on abnormal decrypt rates, `secret.access_denied` bursts, cross-tenant scanning, and orphan decrypts.
