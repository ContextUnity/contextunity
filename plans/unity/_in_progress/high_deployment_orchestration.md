# Deployment Orchestration & Auto-Registration

> **Canonical Status (2026-03-16)**: Moved under `plans/unity/_in_progress` because this plan conflicts with the new manifest-first integration model.
> It is preserved as an active input, but it must now be reconciled with the unified `contextunity.project.yaml` contract before further implementation.


> **Status**: PLAN
> **Created**: 2026-02-16
> **Priority**: HIGH
> **Scope**: Infrastructure — all services (Brain, Router, Worker, View, Commerce)
> **Depends on**: `unity/mid_health_checks_kubernetes.md` (health probes, graceful shutdown)

---

## 0. Executive Summary

This plan covers the full deployment lifecycle of the ContextUnity stack:

1. **Auto-Registration & Service Discovery** — components register themselves on startup, deregister on shutdown
2. **Parallel Instances & Load Balancing** — multiple Brain/Router/Worker instances with gRPC-native balancing
3. **State Persistence** — survive component restarts; all state in Redis / PostgreSQL
4. **Temporal Worker Database Configuration** — production-grade Temporal persistence
5. **Multi-Tier Memory Architecture** — comparison with Redis for AI, what to adopt
6. **Deployment Targets** — LXC/VM, Kubernetes, AWS/GCloud

---

## 1. Auto-Registration of Components

### 1.1 Current State

`contextcore.discovery` already provides Redis-based service discovery:

```python
# Register on startup (returns heartbeat task)
task = await register_service(
    service="brain", instance="shared",
    endpoint="192.168.77.10:50051",
    tenants=["traverse", "pinkpony"]
)

# Discover from anywhere
services = discover_services(service_type="brain", tenant_id="traverse")
endpoints = discover_endpoints("brain", tenant_id="traverse")
```

**Key properties**:
- `ServiceInfo`: service, instance, endpoint, tenants[], metadata{}
- Heartbeat: `SETEX` with TTL (default 30s), refreshed every TTL/2
- Deregistration: explicit `DELETE` on shutdown + TTL expiry as fallback
- Graceful degradation: if `redis` is not installed or `REDIS_URL` is unset — no-ops

### 1.2 Gaps

| Gap | Impact | Fix |
|-----|--------|-----|
| Services don't call `register_service()` in their `serve()` | Discovery returns nothing | Wire into Brain/Router/Worker/View startup |
| No load-aware metadata | Can't distribute by load | Add `cpu_usage`, `active_connections`, `queue_depth` |
| No capability advertisement | Router can't find "brain with commerce support" | Add `capabilities: ["knowledge", "news", "commerce"]` to `metadata` |
| ContextView hardcodes `BRAIN_CONFIGS` | Manual config update when Brain instance changes | ContextView already has auto-discovery fallback — just wire Brain registration |
| No reconnect on discovery | Client caches stale endpoint | Implement periodic refresh in SDK clients |

### 1.3 Implementation: Service Self-Registration

Every service's `serve()` function must call `register_service()` after port binding succeeds.

```python
# brain serve()
async def serve():
    server = grpc.aio.server(...)
    # ... register servicers, bind port ...
    await server.start()

    # ── Auto-register ────────────────────────
    heartbeat_task = await register_service(
        service="brain",
        instance=os.getenv("BRAIN_INSTANCE_NAME", "default"),
        endpoint=f"{_get_advertised_host()}:{port}",
        tenants=_parse_tenants(os.getenv("BRAIN_TENANTS", "")),
        metadata={
            "version": __version__,
            "capabilities": ["knowledge", "news", "taxonomy", "graph"],
        },
    )

    # On shutdown, cancel heartbeat (triggers deregistration)
    async def _shutdown():
        if heartbeat_task:
            heartbeat_task.cancel()
        await server.stop(grace=10)

    loop.add_signal_handler(signal.SIGTERM, lambda: asyncio.ensure_future(_shutdown()))
    await server.wait_for_termination()
```

**Helper: advertised host**:
```python
def _get_advertised_host() -> str:
    """Return the host that OTHER services should use to reach this instance."""
    return os.getenv("ADVERTISED_HOST", socket.gethostname())
```

### 1.4 Project Auto-Connection

Projects (e.g., Traverse, PinkPony) connect to services via SDK. Currently they use static env vars (`CONTEXT_BRAIN_URL`). The auto-connection flow:

```
Project Startup
    │
    ▼
contextcore.discover_endpoints("brain", tenant_id="traverse")
    │
    ├─ Result: {"shared": "10.0.0.5:50051"}
    │          or {"shared": "10.0.0.5:50051", "backup": "10.0.0.6:50051"}
    │
    ▼
BrainClient(endpoint=chosen_endpoint)
```

**SDK Enhancement: `SmartBrainClient`**

```python
# contextcore/sdk/smart_client.py

class SmartBrainClient(BrainClient):
    """BrainClient with auto-discovery and failover."""

    def __init__(self, tenant_id: str, redis_url: str | None = None):
        self._tenant_id = tenant_id
        self._redis_url = redis_url
        endpoint = self._discover_or_fallback()
        super().__init__(endpoint=endpoint)

    def _discover_or_fallback(self) -> str:
        """Try Redis discovery, fall back to CONTEXT_BRAIN_URL env var."""
        endpoints = discover_endpoints("brain", tenant_id=self._tenant_id, redis_url=self._redis_url)
        if endpoints:
            # Pick first available (future: pick by load, latency)
            return next(iter(endpoints.values()))
        # Fallback to static env var
        return os.getenv("CONTEXT_BRAIN_URL", "localhost:50051")
```

---

## 2. Parallel Instances & Load Balancing

### 2.1 Architecture

```
                    ┌─────────────────────┐
                    │    Redis             │
                    │  Service Discovery   │
                    │  brain:shared → :51  │
                    │  brain:backup → :52  │
                    │  router:A    → :50   │
                    │  router:B    → :60   │
                    └────────┬────────────┘
                             │ discover_endpoints()
                    ┌────────▼────────────┐
                    │   Client / Project  │
                    │  SmartBrainClient    │
                    │  (round-robin /     │
                    │   weighted pick)     │
                    └─────────────────────┘
```

### 2.2 gRPC Load Balancing Strategies

| Strategy | When to use | Implementation |
|----------|------------|----------------|
| **Client-side round-robin** | Development, LXC/VM | SDK discovers N endpoints, rotates per call |
| **Envoy / Traefik proxy** | K8s sidecar model | Service mesh handles it; SDK points to `localhost:XY` |
| **K8s Service + headless** | K8s native | gRPC uses `dns:///brain.default.svc.cluster.local` |
| **AWS ALB / GCP ILB** | Cloud-managed | Cloud load balancer with gRPC support (HTTP/2) |

**gRPC-native client-side balancing** (for non-K8s):

```python
# In SmartBrainClient or BrainClient factory
import grpc

def _create_channel(endpoints: list[str]) -> grpc.aio.Channel:
    """Create a gRPC channel with client-side load balancing."""
    if len(endpoints) == 1:
        return grpc.aio.insecure_channel(endpoints[0])

    # Use pick_first or round_robin via DNS or direct addresses
    # For direct addresses, we fake a resolver
    target = f"ipv4:{','.join(endpoints)}"  # "ipv4:10.0.0.5:50051,10.0.0.6:50051"
    return grpc.aio.insecure_channel(
        target,
        options=[
            ("grpc.lb_policy_name", "round_robin"),
            ("grpc.service_config", '{"loadBalancingConfig": [{"round_robin": {}}]}'),
        ],
    )
```

### 2.3 Scaling Constraints

| Service | Stateless? | Can scale horizontally? | Notes |
|---------|-----------|------------------------|-------|
| **Brain** | ✅ (state in Postgres) | ✅ Multiple instances, same DB schema | Use `search_path` for tenant isolation |
| **Router** | ✅ (state in Brain/Redis) | ✅ Each instance is independent | LLM provider quotas are the bottleneck |
| **Worker** | ✅ (state in Temporal) | ✅ Temporal handles task distribution | Scale by task queue — more workers = faster |
| **View** | ✅ (state in Django DB) | ✅ Standard Django scaling | Session backend must be Redis (not default) |
| **Commerce** | ⚠️ (Django ORM state) | ⚠️ Read replicas OK, write needs care | DB connection pool limits |

### 2.4 Instance Naming Convention

```
SERVICE_INSTANCE_NAME=<purpose>-<ordinal>
```

Examples:
- `brain-shared-0`, `brain-shared-1` — shared Brain replicas
- `brain-nszu-0` — dedicated NSZU Brain
- `router-default-0`, `router-default-1`
- `worker-harvest-0`, `worker-harvest-1` — workers for harvest queue

---

## 3. State Persistence (Survive Restarts)

### 3.1 Principle: Zero In-Memory State

Every piece of mutable state must be externalized. This is the **continuation** of the done plan `router/done/mid_multi_instance_safe_state.md`.

| State Type | Current Location | Target Location | TTL |
|-----------|-----------------|----------------|-----|
| Token revocation list | ❌ in-memory | ✅ Redis (`contextunity:revoked:{kid}`) | Token lifetime (e.g. 1h) |
| Agent session context | ❌ in-memory dict | ✅ Redis (`contextunity:sessions:{session_id}`) | 30min |
| Service registry | ✅ Redis | ✅ Redis (no change) | 30s heartbeat |
| Workflow state | ✅ Temporal DB | ✅ Temporal DB | Workflow retention |
| Knowledge graph | ✅ PostgreSQL | ✅ PostgreSQL | Permanent |
| LLM prompt cache | ❌ in-memory (per-Router) | ✅ Redis semantic cache (see §5) | 1h |
| Episodic memory | ✅ PostgreSQL (Brain) | ✅ PostgreSQL (no change) | Configurable |
| Config / feature flags | ❌ env vars (static) | ✅ Redis + env var defaults | On-change push |

### 3.2 Redis Key Namespace

```
contextunity:
├── services:                   # Service discovery (existing)
│   ├── brain:shared            # ServiceInfo JSON
│   ├── router:default-0
│   └── worker:harvest-0
├── revoked:                    # Token revocation (ContextShield)
│   └── {kid}:{jti}            # TTL = token exp
├── sessions:                   # Agent sessions
│   └── {session_id}           # JSON: messages, agent_state
├── cache:                      # Semantic / response cache
│   ├── llm:{hash}             # LLM response cache (TTL: 1h)
│   └── embedding:{hash}       # Embedding cache (TTL: 24h)
├── config:                     # Dynamic configuration
│   ├── feature_flags          # JSON: {flag_name: bool}
│   └── rate_limits            # per-tenant rate limits
└── locks:                      # Distributed locks (Temporal dedup)
    └── {resource_id}           # SETNX with TTL
```

### 3.3 Session State Externalization

```python
# contextcore/session.py (new module)

class RedisSessionStore:
    """Externalize agent session state to Redis."""

    def __init__(self, redis_url: str, prefix: str = "contextunity:sessions"):
        self._redis = aioredis.from_url(redis_url, decode_responses=True)
        self._prefix = prefix

    async def get(self, session_id: str) -> dict | None:
        raw = await self._redis.get(f"{self._prefix}:{session_id}")
        return json.loads(raw) if raw else None

    async def set(self, session_id: str, state: dict, ttl: int = 1800) -> None:
        await self._redis.setex(
            f"{self._prefix}:{session_id}", ttl, json.dumps(state)
        )

    async def delete(self, session_id: str) -> None:
        await self._redis.delete(f"{self._prefix}:{session_id}")
```

---

## 4. Temporal Worker Database Configuration

### 4.1 Current State

The existing `docker-compose.yml` uses `temporalio/auto-setup:1.24` with shared `postgres` service. This is development-only.

### 4.2 Production Temporal Database Architecture

Temporal requires **two separate database schemas** (not two separate DBs necessarily):

| Schema | Purpose | Tables |
|--------|---------|--------|
| `temporal` | Workflow execution state | Executions, history events, tasks, activity info |
| `temporal_visibility` | Advanced visibility (search queries) | Visibility records, custom search attributes |

### 4.3 Database Options

| Option | When | Config |
|--------|------|--------|
| **Same PostgreSQL, separate schemas** | LXC/VM, dev | `POSTGRES_SEEDS=postgres`, auto-setup creates schemas |
| **Separate PostgreSQL instances** | Production, high-volume | Better isolation; Temporal DB has heavy Write I/O |
| **Temporal Cloud** | AWS/GCloud SaaS | No DB management; hosted at `<namespace>.tmprl.cloud:7233` |

### 4.4 Production Docker Compose (Temporal)

```yaml
services:
  # ── Temporal Database (SEPARATE from Brain/Commerce) ──
  temporal-db:
    image: postgres:16
    environment:
      POSTGRES_USER: temporal
      POSTGRES_PASSWORD: ${TEMPORAL_DB_PASSWORD:-temporal_dev}
      POSTGRES_DB: temporal
    ports:
      - "5434:5432"
    volumes:
      - temporal_db_data:/var/lib/postgresql/data
    deploy:
      resources:
        limits:
          memory: 512M

  # ── Temporal Server ──
  temporal:
    image: temporalio/auto-setup:1.24
    environment:
      - DB=postgresql
      - DB_PORT=5432
      - POSTGRES_USER=temporal
      - POSTGRES_PWD=${TEMPORAL_DB_PASSWORD:-temporal_dev}
      - POSTGRES_SEEDS=temporal-db
      - DYNAMIC_CONFIG_FILE_PATH=config/dynamicconfig/development.yaml
      # Visibility: use same PostgreSQL (for < 100k workflows)
      - ENABLE_ES=false
    ports:
      - "7233:7233"
    depends_on:
      temporal-db:
        condition: service_healthy
    volumes:
      - ./temporal-config:/etc/temporal/config/dynamicconfig

  # ── Temporal UI ──
  temporal-ui:
    image: temporalio/ui:2.26.2
    environment:
      - TEMPORAL_ADDRESS=temporal:7233
    ports:
      - "8080:8080"
    depends_on:
      - temporal

volumes:
  temporal_db_data:
```

### 4.5 Temporal Dynamic Config (Production Tuning)

```yaml
# temporal-config/development.yaml
system.forceSearchAttributesCacheRefreshOnRead:
  - value: true
    constraints: {}
limit.maxIDLength:
  - value: 255
    constraints: {}
# Workflow retention (default 7 days, prod = 30)
history.retention:
  - value: 720h  # 30 days
    constraints: {}
# Rate limits (per namespace)
frontend.rps:
  - value: 400
    constraints: {}
```

### 4.6 Worker Task Queue Design

```
Task Queues:
├── commerce-tasks          # Harvester, Gardener, product sync
│   ├── Worker: commerce-worker-0
│   └── Worker: commerce-worker-1
├── news-tasks              # PinkPony news pipeline
│   └── Worker: news-worker-0
├── brain-sync-tasks        # Cross-service sync (episodic → long-term)
│   └── Worker: brain-sync-worker-0
└── maintenance-tasks       # Cleanup, archival, analytics
    └── Worker: maintenance-worker-0
```

Each queue can be scaled independently by adding more workers polling the same queue.

---

## 5. Multi-Tier Memory Architecture

### 5.1 Current Memory Tiers in ContextUnity

| Tier | Storage | Latency | Purpose | Implemented |
|------|---------|---------|---------|-------------|
| **L1: Working Memory** | In-process (LangGraph state) | µs | Current conversation/graph state | ✅ LangGraph |
| **L2: Session Memory** | Redis | 1-5ms | Cross-request context within session | ⚠️ Planned (§3.3) |
| **L3: Episodic Memory** | PostgreSQL (Brain) | 5-50ms | `AddEpisode` — conversation history | ✅ Brain gRPC |
| **L4: Semantic Memory** | PostgreSQL + pgvector (Brain) | 10-100ms | Vector search, knowledge nodes | ✅ Brain gRPC |
| **L5: Knowledge Graph** | PostgreSQL (Brain) | 10-100ms | Entity relations, taxonomy | ✅ Brain gRPC |
| **L6: Archival** | PostgreSQL / blob storage | 100ms+ | Raw documents, audit trail | ✅ Brain + Commerce |

### 5.2 Comparison with Redis for AI

Redis for AI offers these capabilities. Here's what applies and what doesn't:

| Redis for AI Feature | ContextUnity Equivalent | Verdict |
|---------------------|------------------------|---------|
| **Vector Database** (HNSW/FLAT) | pgvector (Brain) — PostgreSQL native | **SKIP** — pgvector is our L4, battle-tested, co-located with relational data. Redis vector would add operational complexity for marginal latency gains. |
| **Semantic Caching** (LangCache) | Nothing (no LLM response caching) | **ADOPT** — Redis semantic cache for LLM responses. High ROI: deduplicate identical/similar queries, cut LLM costs 20-30%. |
| **Agent Memory Server** (Working + Long-term) | L1 (LangGraph) + L3/L4 (Brain) | **SKIP** — ContextBrain already covers long-term memory. Redis AMS's "working memory" is useful concept → implement as L2 in Redis (§3.3), but don't need their server. |
| **Feature Store** | Nothing | **SKIP for now** — relevant for ML pipelines, not current agent workloads. Revisit when predictive analytics (§enterprise plan) is implemented. |
| **Pub/Sub Messaging** | Nothing (services poll or use gRPC) | **CONSIDER** — Redis PubSub for real-time config push, event broadcasting across instances. Lightweight alternative to dedicated message broker. |
| **Hybrid Search** (vector + text + filter) | Brain's `Search` RPC does vector + metadata filter | **SKIP** — Brain already combines pgvector similarity with SQL filtering. Redis hybrid adds RediSearch module overhead without clear benefit. |

### 5.3 What We Adopt from Redis for AI

#### 5.3.1 Semantic Cache (L1.5 — between LLM and Application)

```
User Query → Hash → Redis Lookup
                      │
                      ├─ HIT → Return cached response (1-5ms)
                      │
                      └─ MISS → LLM Call → Cache response → Return
```

**Implementation** (in ContextRouter, before LLM call):

```python
# contextrouter/cache/semantic_cache.py

class SemanticCache:
    """Cache LLM responses by semantic similarity of prompts."""

    def __init__(self, redis_url: str, ttl: int = 3600):
        self._redis = aioredis.from_url(redis_url)
        self._ttl = ttl
        self._prefix = "contextunity:cache:llm"

    async def get(self, prompt_hash: str) -> str | None:
        """Check cache for a prompt hash."""
        return await self._redis.get(f"{self._prefix}:{prompt_hash}")

    async def set(self, prompt_hash: str, response: str) -> None:
        """Cache an LLM response."""
        await self._redis.setex(f"{self._prefix}:{prompt_hash}", self._ttl, response)

    @staticmethod
    def hash_prompt(prompt: str, model: str, temperature: float) -> str:
        """Deterministic hash for cache key."""
        import hashlib
        key = f"{model}:{temperature}:{prompt}"
        return hashlib.sha256(key.encode()).hexdigest()
```

**Cost savings estimate**: For a typical 1000 queries/day workload with 30% repetition:
- Without cache: 1000 × $0.01 = $10/day
- With cache: 700 × $0.01 = $7/day → **30% savings**

#### 5.3.2 Redis PubSub for Config Broadcast

When a config changes (e.g., feature flag, rate limit), the change propagates instantly to all instances:

```python
# On config change (from ContextView admin):
await redis.publish("contextunity:config:update", json.dumps({
    "key": "rate_limits.traverse.queries_per_minute",
    "value": 100,
}))

# Each service subscribes on startup:
async def _config_listener():
    pubsub = redis.pubsub()
    await pubsub.subscribe("contextunity:config:update")
    async for message in pubsub.listen():
        if message["type"] == "message":
            update = json.loads(message["data"])
            apply_config_update(update)
```

### 5.4 Memory Tier Summary (After Adoption)

```
┌──────────────────────────────────────────────────────────────┐
│                    ContextUnity Memory Tiers                   │
│                                                               │
│  L0: Semantic Cache   [Redis]     1ms    LLM response dedup  │
│  L1: Working Memory   [Process]   µs     LangGraph state     │
│  L2: Session Memory   [Redis]     5ms    Agent sessions      │
│  L3: Episodic Memory  [Postgres]  50ms   Conversation history│
│  L4: Semantic Memory  [Postgres]  100ms  Vector search (RAG) │
│  L5: Knowledge Graph  [Postgres]  100ms  Entity relations    │
│  L6: Archival         [Postgres]  200ms  Raw data, audit     │
│                                                               │
│  Redis handles: L0 (cache), L2 (sessions), discovery,        │
│                 revocation, config broadcast, locks           │
│  Postgres handles: L3-L6 (truth), Temporal, Commerce/Django  │
└──────────────────────────────────────────────────────────────┘
```

---

## 6. Deployment Targets

### 6.1 Tier 1: LXC Containers / VM (Current — Development & Small Production)

**Target**: Single host or small cluster of 2-4 machines.

```
┌──────────────────────────────────────────────────────────┐
│  Host: 192.168.77.10  (LXC / VM)                         │
│                                                           │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐        │
│  │ Brain:50051 │ │Router:50050 │ │Worker:50052 │        │
│  │ (uv run)    │ │ (uv run)    │ │ (uv run)    │        │
│  └──────┬──────┘ └──────┬──────┘ └──────┬──────┘        │
│         │               │               │                │
│  ┌──────▼───────────────▼───────────────▼──────┐        │
│  │              docker compose                   │        │
│  │  PostgreSQL:5432  Redis:6379  Temporal:7233   │        │
│  └──────────────────────────────────────────────┘        │
└──────────────────────────────────────────────────────────┘
```

**Deployment method**: `start_contextunity_services.sh` (existing).

**Scaling**: Start multiple instances on different ports:
```bash
# Brain instance 1 (shared)
BRAIN_PORT=50051 BRAIN_INSTANCE_NAME=shared-0 uv run python -m contextbrain &
# Brain instance 2 (shared replica)
BRAIN_PORT=50055 BRAIN_INSTANCE_NAME=shared-1 uv run python -m contextbrain &
```

**Process management**: Replace raw `uv run &` with `systemd` units:

```ini
# /etc/systemd/system/contextbrain@.service
[Unit]
Description=ContextBrain Instance %i
After=network.target postgresql.service redis.service

[Service]
Type=simple
User=contextunity
WorkingDirectory=/opt/contextunity/services/contextbrain
EnvironmentFile=/opt/contextunity/infrastructure/.env.services
Environment=BRAIN_INSTANCE_NAME=%i
ExecStart=/usr/local/bin/uv run python -m contextbrain
Restart=on-failure
RestartSec=5s
TimeoutStopSec=30s  # Grace period for SIGTERM

[Install]
WantedBy=multi-user.target
```

Usage:
```bash
systemctl enable --now contextbrain@shared-0
systemctl enable --now contextbrain@shared-1
systemctl enable --now contextrouter@default-0
systemctl enable --now contextworker@harvest-0
```

### 6.2 Tier 2: Kubernetes (Production)

**Requires**: `unity/mid_health_checks_kubernetes.md` implemented first.

#### 6.2.1 Namespace Layout

```
contextunity (namespace)
├── brain (Deployment, replicas: 2)
│   ├── brain-0 (Pod)
│   └── brain-1 (Pod)
├── router (Deployment, replicas: 2)
├── worker-commerce (Deployment, replicas: 3)  # scales with task volume
├── worker-news (Deployment, replicas: 1)
├── view (Deployment, replicas: 1)
├── postgres (StatefulSet, replicas: 1)        # or external RDS
├── redis (StatefulSet, replicas: 1)           # or ElastiCache
└── temporal (Deployment, replicas: 1)         # or Temporal Cloud
```

#### 6.2.2 Brain Deployment Manifest

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: brain
  namespace: contextunity
  labels:
    app.kubernetes.io/name: contextbrain
    app.kubernetes.io/component: memory
spec:
  replicas: 2
  selector:
    matchLabels:
      app: brain
  template:
    metadata:
      labels:
        app: brain
    spec:
      terminationGracePeriodSeconds: 30
      containers:
        - name: brain
          image: ghcr.io/contextunity/contextbrain:latest
          ports:
            - containerPort: 50051
              name: grpc
              protocol: TCP
          env:
            - name: BRAIN_DATABASE_URL
              valueFrom:
                secretKeyRef:
                  name: brain-secrets
                  key: database-url
            - name: REDIS_URL
              valueFrom:
                configMapKeyRef:
                  name: shared-config
                  key: redis-url
            - name: BRAIN_INSTANCE_NAME
              valueFrom:
                fieldRef:
                  fieldPath: metadata.name  # e.g. brain-abc12
          livenessProbe:
            grpc:
              port: 50051
            initialDelaySeconds: 10
            periodSeconds: 15
          readinessProbe:
            grpc:
              port: 50051
            initialDelaySeconds: 5
            periodSeconds: 10
          startupProbe:
            grpc:
              port: 50051
            failureThreshold: 12
            periodSeconds: 5
          resources:
            requests:
              cpu: 250m
              memory: 512Mi
            limits:
              cpu: "1"
              memory: 1Gi
---
apiVersion: v1
kind: Service
metadata:
  name: brain
  namespace: contextunity
spec:
  type: ClusterIP
  ports:
    - port: 50051
      targetPort: grpc
      protocol: TCP
  selector:
    app: brain
```

#### 6.2.3 Headless Service for gRPC Client-Side Balancing

```yaml
apiVersion: v1
kind: Service
metadata:
  name: brain-headless
  namespace: contextunity
spec:
  clusterIP: None  # headless — returns all pod IPs
  ports:
    - port: 50051
      targetPort: grpc
  selector:
    app: brain
```

gRPC client uses:
```python
channel = grpc.aio.insecure_channel(
    "dns:///brain-headless.contextunity.svc.cluster.local:50051",
    options=[("grpc.lb_policy_name", "round_robin")],
)
```

#### 6.2.4 Worker HPA (Horizontal Pod Autoscaler)

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: worker-commerce
  namespace: contextunity
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: worker-commerce
  minReplicas: 1
  maxReplicas: 10
  metrics:
    - type: External
      external:
        metric:
          name: temporal_task_queue_depth
          selector:
            matchLabels:
              queue: commerce-tasks
        target:
          type: AverageValue
          averageValue: "50"  # scale up when > 50 tasks pending
```

### 6.3 Tier 3: AWS / GCloud

#### 6.3.1 AWS Architecture

```
┌────────────────────────────────────────────────────────────┐
│  VPC: contextunity-prod                                     │
│                                                             │
│  ┌─────────────────┐  ┌─────────────────┐                  │
│  │  ECS Fargate     │  │  ECS Fargate     │                  │
│  │  Brain (x2)      │  │  Router (x2)     │                  │
│  └────────┬─────────┘  └────────┬─────────┘                  │
│           │  NLB (gRPC)         │  NLB (gRPC)                │
│  ┌────────▼─────────────────────▼─────────┐                  │
│  │            Internal NLB                  │                  │
│  └────────┬────────────────────────────────┘                  │
│           │                                                   │
│  ┌────────▼─────────┐  ┌─────────────────┐                  │
│  │  RDS PostgreSQL  │  │  ElastiCache     │                  │
│  │  (pgvector)      │  │  (Redis 7)       │                  │
│  │  Multi-AZ        │  │  Cluster mode    │                  │
│  └──────────────────┘  └─────────────────┘                  │
│                                                             │
│  ┌─────────────────┐                                        │
│  │  Temporal Cloud  │  (or self-hosted on ECS)              │
│  └─────────────────┘                                        │
└────────────────────────────────────────────────────────────┘
```

**Key decisions**:
- **ECS Fargate** over EKS — simpler for 5-10 services, no cluster management
- **RDS with pgvector** — managed PostgreSQL, Multi-AZ, automated backups
- **ElastiCache Redis** — managed Redis for discovery/sessions/cache
- **Temporal Cloud** — eliminates Temporal infrastructure management
- **NLB** — Network Load Balancer for gRPC (HTTP/2 support required; ALB works too with gRPC target group)

#### 6.3.2 GCloud Architecture

```
┌────────────────────────────────────────────────────────────┐
│  GCP: contextunity-prod                                     │
│                                                             │
│  ┌─────────────────┐  ┌─────────────────┐                  │
│  │  Cloud Run       │  │  Cloud Run       │                  │
│  │  Brain (x2)      │  │  Router (x2)     │                  │
│  │  (gRPC enabled)  │  │                   │                  │
│  └────────┬─────────┘  └────────┬─────────┘                  │
│           │                     │                            │
│  ┌────────▼─────────────────────▼─────────┐                  │
│  │         Internal Load Balancer           │                  │
│  └────────┬────────────────────────────────┘                  │
│           │                                                   │
│  ┌────────▼─────────┐  ┌─────────────────┐                  │
│  │  Cloud SQL        │  │  Memorystore     │                  │
│  │  (PostgreSQL 16)  │  │  (Redis 7)       │                  │
│  │  + pgvector ext   │  │                   │                  │
│  └──────────────────┘  └─────────────────┘                  │
│                                                             │
│  ┌─────────────────┐                                        │
│  │  Temporal Cloud  │  (or GKE Autopilot)                   │
│  └─────────────────┘                                        │
└────────────────────────────────────────────────────────────┘
```

**GCloud advantage**: Cloud Run has native gRPC support, auto-scaling to zero, and usage-based pricing. Ideal for low-traffic tenants.

---

## 7. Docker Image Strategy

### 7.1 Multi-Stage Dockerfile (Standard for All Services)

```dockerfile
# ── Build stage ──
FROM python:3.12-slim AS builder
WORKDIR /app

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy workspace (for local deps)
COPY pyproject.toml uv.lock ./
COPY src/ src/
RUN uv sync --frozen --no-dev --compile-bytecode

# ── Runtime stage ──
FROM python:3.12-slim AS runtime
WORKDIR /app

# Install grpc_health_probe (for K8s/Docker health checks)
RUN apt-get update && apt-get install -y --no-install-recommends wget && \
    wget -qO /usr/local/bin/grpc_health_probe \
    https://github.com/grpc-ecosystem/grpc-health-probe/releases/download/v0.4.25/grpc_health_probe-linux-amd64 && \
    chmod +x /usr/local/bin/grpc_health_probe && \
    apt-get remove -y wget && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src /app/src

ENV PATH="/app/.venv/bin:$PATH"

# Standard health check
HEALTHCHECK --interval=10s --timeout=5s --retries=3 --start-period=15s \
    CMD ["grpc_health_probe", "-addr=:50051"]

EXPOSE 50051
CMD ["python", "-m", "contextbrain"]
```

### 7.2 CI/CD: Build + Push

```yaml
# .github/workflows/docker-build.yml
name: Build Docker Images
on:
  push:
    branches: [main]
    paths: ['services/**']

jobs:
  build:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        service: [contextbrain, contextrouter, contextworker, contextview]
    steps:
      - uses: actions/checkout@v4
      - uses: docker/setup-buildx-action@v3
      - uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - uses: docker/build-push-action@v5
        with:
          context: services/${{ matrix.service }}
          push: true
          tags: ghcr.io/contextunity/${{ matrix.service }}:latest
          cache-from: type=gha
          cache-to: type=gha,mode=max
```

---

## 8. Implementation Roadmap

### Phase 1: Auto-Registration (Week 1)

- [ ] Wire `register_service()` into Brain's `serve()` with heartbeat
- [ ] Wire `register_service()` into Router's `serve()` with heartbeat
- [ ] Wire `register_service()` into Worker's `serve()` with heartbeat
- [ ] Wire `register_service()` into View's startup with heartbeat
- [ ] Add `ADVERTISED_HOST` env var support to all services
- [ ] Verify ContextView auto-discovers all running instances
- [ ] Add capability metadata (version, capabilities list)
- [ ] Tests: start 2 Brain instances → ContextView shows both

### Phase 2: State Externalization (Week 2)

- [ ] Create `contextcore/session.py` — `RedisSessionStore`
- [ ] Move Router agent session state from in-memory to Redis
- [ ] Ensure token revocation (Shield) uses Redis (may already work)
- [ ] Define Redis key namespace document (§3.2)
- [ ] Tests: restart Router → sessions survive

### Phase 3: Semantic Cache (Week 2-3)

- [ ] Create `contextrouter/cache/semantic_cache.py`
- [ ] Integrate cache into Router's LLM call path (before `model.generate()`)
- [ ] Add cache hit/miss metrics (Logfire/Langfuse)
- [ ] Tests: identical prompts → second call returns cached result
- [ ] Measure LLM cost reduction

### Phase 4: Temporal Production Config (Week 3)

- [ ] Create separate `temporal-db` service in docker-compose
- [ ] Add `temporal-config/development.yaml` for dynamic config
- [ ] Configure workflow retention (30 days prod)
- [ ] Create task queue documentation for each project
- [ ] Tests: Temporal workflows survive Temporal server restart

### Phase 5: Docker Images (Week 3-4)

- [ ] Create multi-stage Dockerfile for Brain
- [ ] Create multi-stage Dockerfile for Router
- [ ] Create multi-stage Dockerfile for Worker
- [ ] Create multi-stage Dockerfile for View
- [ ] Add `grpc_health_probe` to all images
- [ ] CI/CD: GitHub Actions build + push to GHCR
- [ ] Tests: `docker compose up` starts all services with health checks

### Phase 6: K8s Manifests (Week 4-5)

- [ ] Create K8s Deployment + Service for Brain (2 replicas)
- [ ] Create K8s Deployment + Service for Router (2 replicas)
- [ ] Create K8s Deployment for Worker per task queue
- [ ] Create headless Service for gRPC client-side load balancing
- [ ] Create ConfigMap and Secrets for configuration
- [ ] Create HPA for Worker auto-scaling
- [ ] Test rolling update with zero downtime

### Phase 7: Cloud Deployment Guides (Week 5-6)

- [ ] AWS deployment guide: ECS Fargate + RDS + ElastiCache
- [ ] GCloud deployment guide: Cloud Run + Cloud SQL + Memorystore
- [ ] Terraform/Pulumi modules for infrastructure provisioning
- [ ] Document Temporal Cloud integration

---

## 9. Definition of Done

### Core Requirements
- [ ] Every gRPC service self-registers in Redis on startup
- [ ] Every service deregisters on graceful shutdown (SIGTERM)
- [ ] ContextView auto-discovers all services without static config
- [ ] Router and Brain can run as 2+ instances with correct load distribution
- [ ] Zero state is lost on service restart (all in Redis/PostgreSQL/Temporal)
- [ ] LLM response cache reduces redundant API calls by ≥20%
- [ ] Temporal uses a dedicated database (not shared with Brain/Commerce)

### Deployment Requirements
- [ ] All services have production-ready Docker images
- [ ] `docker compose up` starts full stack with health checks
- [ ] K8s manifests deploy full stack with probes + auto-scaling
- [ ] At least one cloud deployment guide is tested end-to-end

---

## 10. Related Plans

| Plan | Relation |
|------|----------|
| `unity/mid_health_checks_kubernetes.md` | **Prerequisite** — health probes, graceful shutdown (Phase 1 blocker) |
| `router/done/mid_multi_instance_safe_state.md` | **Completed** — state externalization design (this plan implements it) |
| `unity/high_public_upstream_sync.md` | **Adjacent** — upstream sync feeds into Docker image builds |
| `shield/high_secrets_vault_and_encryption.md` | **Adjacent** — key management for K8s Secrets and KMS |
| `unity/high_enterprise_analytics_platform.md` | **Future** — analytics depends on deployed observable stack |
