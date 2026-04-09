# Deployment Orchestration & Auto-Registration

> **Status**: PLAN
> **Created**: 2026-02-16
> **Updated**: 2026-04-01
> **Scope**: Infrastructure — all services (Brain, Router, Worker, View, Commerce)
> **Depends on**: `infra/mid_graceful_shutdown_systemd.md`

---

## 1. Auto-Registration of Backend Services (Redis)

ContextUnity relies on **Redis-based service discovery** for internal load balancing across stateless components to avoid hardcoding VM IPs.

- **ServiceInfo**: Contains `service` name, `instance` ID, and `endpoint` (IP:Port).
- **Graceful degradation**: If `redis` is unavailable during startup, services fallback to environment variable definitions, though this is heavily discouraged for production.
- **Project Auto-Connection**: Sub-projects (Project A, Project B) utilize the internal SDK to locate services dynamically by querying Redis.

*Notice*: The **ContextWorker** does NOT participate in custom Redis capability advertisement or tool discovery registries. 

---

## 2. Stateless Temporal Operations (ContextWorker)

ContextWorker acts as a **dumb thin execution node**.
- **No Custom Registry**: The Router does not "search" Redis to see which worker supports what features.
- **Queue-Based Routing**: The Router serves as the origin edge and issues commands natively: `temporal_client.execute_workflow("ExtractionTask", task_queue="harvesting")`. Temporal's underlying architecture inherently provisions and routes tasks to whichever `ContextWorker` is active and polling that particular task queue.
- **Tool Ownership**: All sophisticated custom agent *Tools* and *Plugins* reside fully within the **Router's** domain. The Worker is oblivious to agent architecture; it merely computes opaque functions reliably.

---

## 3. Parallel Instances & Load Balancing

For heavy-lifting nodes like Brain and Router, components scale horizontally naturally.

### Load Balancing Strategies
- **Client-Side Round-Robin**: For direct operations, the ContextCore SDK implements gRPC client-side load balancing by dynamically constructing the channel target list from Redis discovery results.

### Instance Naming Convention
Services run with an environment variable instance name: `SERVICE_INSTANCE_NAME=<purpose>-<ordinal>`.
Examples:
- `brain-production-0`
- `router-production-1`
- `worker-harvest-0` (purely for observability semantics)

---

## 4. State Persistence (Survive Restarts)

ContextUnity architectures expect frequent `systemd` reloading. All logic must be strictly crash-only.
- **Workflow State**: Handled robustly by PostgreSQL (via Temporal Server DB).
- **Knowledge Graph**: Safely stored in PostgreSQL (ContextBrain).
- **Agent Session Context & LRU Prompt Cache**: Exclusively stored in Redis keys (`contextunity:sessions:` and `contextunity:cache:`).
