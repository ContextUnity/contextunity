# ContextUnity Service Mesh & Discovery Architecture

> Created: 2026-02-16
> Updated: 2026-04-02
> Status: Active Architecture
> Location: `plans/_platform/`

## Problem

Initially, each ContextUnity service discovered others through **hardcoded env vars**:

```
# cu-router .env
CU_BRAIN_GRPC_URL=192.168.77.123:50051
CU_SHIELD_GRPC_HOST=192.168.77.122:50054
CU_ZERO_GRPC_HOST=192.168.77.127:50053  ← forgotten env → PII is broken
```

**Consequences of the old approach:**
- When adding a service → update env for all dependents → restart
- Forgot an env var → service silently degrades (e.g. PII masking)
- IP changed → manual edits in inventory + redeploy
- No health checks — a service can crash, and dependents won't know

## Current Topology & Resolution

ContextUnity relies on 7+ LXC containers hosting 8+ services. To solve the discovery problem without adding heavy overhead (like Consul, Linkerd, or Envoy), the platform adopted a **Hybrid Redis + Tailscale** mesh.

### 1. Tailscale & MagicDNS (Network Layer)

**Zero-config mesh VPN with auto-DNS.**

- Each LXC gets a Tailscale identity → `cu-brain.tailnet-xxxx.ts.net`
- MagicDNS provides automatic DNS for all machines in the tailnet.
- ACLs provide network-level security (e.g., `cu-router` can see `cu-brain`, but not `cu-data`).
- WireGuard encryption encrypts all cross-node gRPC traffic out of the box, fulfilling requirements without the complexity of managing an internal CA infrastructure exclusively for service-to-service links.

**Benefit**: Zero infra overhead, encryption by default, multi-site ready.

### 2. Redis-based Service Registry (Application Layer)

While Tailscale provides the network routing and DNS, Redis (already present for Temporal and task queues on `cu-infra`) serves as the active service directory.

```python
# Services announce their presence on startup:
redis.hset("cu:services:grpc", "brain", "cu-brain:50051")
redis.hset("cu:services:http", "view", "cu-view:8300")
```

The core SDK (`contextunity.core.sdk.service_locator`) dynamically queries Redis on cache misses to route RPC calls to the correct internal Tailscale hostname or fallback IP.

**Benefit**: Leverages existing infrastructure, eliminates massive config files, and works natively with the Python SDKs. 

---

## Architecture Summary

| Aspect | Solution |
|--------|----------|
| Transport Encryption | Tailscale (WireGuard) + optional gRPC TLS |
| Name Resolution | Tailscale MagicDNS (`cu-service_name`) |
| Service Catalog & Porting | Redis Hash (`cu:services:*`) |
| Access Control (Network) | Tailscale ACLs |
| Access Control (App) | ContextUnit Protocol (Tokens) & contextunity.shield |

## Deprecated Alternatives

- ❌ **Consul (HashiCorp)**: Industry standard, but "Java-like" operational complexity for a small, dense 8-service LXC cluster makes it overkill.
- ❌ **Envoy/Linkerd Sidecars**: Extreme overkill for LXC containers; designed for Kubernetes churn.
- ❌ **DNS-SD (CoreDNS)**: Good fallback, but requires manual configuration of zone files via Ansible, contrary to the dynamic nature we want.

## Next Steps

1. Completely eliminate `CU_BRAIN_GRPC_URL`, `CU_SHIELD_GRPC_HOST`, etc. from Ansible `.env.j2` templates.
2. Standardize all `contextunity.core` SDK outbound calls to resolve hosts purely via the Redis locator backed by Tailscale DNS names.
