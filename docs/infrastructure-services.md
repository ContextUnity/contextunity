# ContextUnity Infrastructure Services Architecture

This document describes the deployment architecture and scaling principles for the core infrastructure services supporting the ContextUnity service mesh.

## PostgreSQL (Memory & Commerce)
PostgreSQL is the primary state layer for `ContextBrain` (semantic memory) and `ContextCommerce` (catalog).

**Scaling Principles:**
1. **Vertical First:** Due to heavy vector/HNSW index operations (`pgvector`), PostgreSQL scales vertically first (more RAM, more CPU).
2. **Connection Pooling Mandatory:** ContextRouter opens many concurrent gRPC streams. `PgBouncer` (in transaction mode) is mandatory in production to prevent connection starvation.
3. **Storage:** Use high-IOPS NVMe SSDs. HNSW indexes are memory-mapped; the entire index must fit in RAM for latency requirements.

**Security Constraints:**
* Connections must use TLS.
* Application roles (`brain_app`, `commerce_app`) MUST NOT have `SUPERUSER` or `BYPASSRLS`. Row-Level security must enforce B2B isolation.

## Redis (Discovery & Registry)
Redis manages the ephemeral state of the mesh, primarily Service Discovery heartbeats and the Project Registry anti-spoofing mechanism.

**Scaling Principles:**
1. **High Availability:** Deploy in a Highly Available (HA) configuration (e.g., Redis Sentinel or Cloud Managed Redis) to prevent split-brain during master failovers.
2. **Eviction:** Use `allkeys-lru` eviction policy.
3. **Graceful Degradation:** Services must fall back to local/default logic if Redis is unreachable (dev environments).

**Security Constraints:**
* Mandatory `rediss://` scheme (TLS in transit) in production.
* Password authentication is strictly required.

## Temporal (Durable Workflows)
Temporal orchestrates the background jobs of `ContextWorker` (e.g., taxonomy extraction, scraping).

**Scaling Principles:**
1. **Decoupled Architecture:** Temporal scales independently from the Python Workers.
2. **Frontend Cluster:** Scale the Temporal Frontend horizontally behind a load balancer to handle incoming workflow executions.
3. **Database Backend:** Requires its own dedicated PostgreSQL or Cassandra cluster to durably persist workflow event histories.

**Security Constraints:**
* `mTLS` is required between ContextWorker pods and the Temporal Frontend because workflow payloads (inputs/outputs) are sent in plain text over gRPC.

## ContextShield (Secrets & KMS)
ContextShield integrates with external storage to manage secrets securely.

**Scaling Principles:**
1. **Stateless API:** The Shield gRPC endpoints are stateless and scale horizontally.
2. **Caching:** Secrets are cached aggressively in memory (`TTLCache`) to reduce load on the backend vault.

**Security Constraints:**
* **Storage Options:**
  1. `EnvSecretStore`: Useful for local dev, secrets managed via env vars.
  2. `PgSecretStore`: Uses an encrypted-at-rest model inside PostgreSQL. Requires a master key injected via environment.
  3. `VaultSecretStore`: Connects directly to HashiCorp Vault over mTLS.
