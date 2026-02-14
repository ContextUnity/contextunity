# Health Checks & Kubernetes Readiness

> **Status**: PLAN
> **Created**: 2026-02-13
> **Updated**: 2026-02-14
> **Scope**: All services (Core SDK, Brain, Router, Worker, Zero, View, Commerce)

---

## 1. Problem Statement

No service implements standard health checks:
- **No `grpc.health.v1.Health`** registered on any gRPC server
- **No Docker healthchecks** in docker-compose
- **No Kubernetes manifests** exist
- **No graceful shutdown** handlers (SIGTERM → immediate kill)
- `GetServiceHealth` in AdminService is admin-facing introspection, not a probe

**Impact**: K8s deployments will restart healthy pods, route to unready pods, and have no visibility into dependency health.

---

## 2. Current Service Inventory

| Service | Type | Port | Dependencies |
|---------|------|------|-------------|
| **Brain** | gRPC | 50051 | Postgres (pgvector) |
| **Router** | gRPC | 50052 | Brain (gRPC), Redis, LLM providers |
| **Zero** | gRPC | 50053 | — (stateless, in-memory NER) |
| **Worker** | gRPC + Temporal | 50054 | Brain (gRPC), Temporal server |
| **View** | gRPC + Django | 50055 / 8000 | Brain (multi-tenant gRPC), Postgres (Django) |
| **Commerce** | Django (HTTP) | 8000 | Postgres (Django), Brain (gRPC) |
| **Shield** | Library | N/A | — (embedded in Router/Zero) |

---

## 3. Implementation Plan

### 3.1 Core SDK: Health Check Utility (contextcore)

Add `contextcore.health` module — reusable by all gRPC services.

```python
# contextcore/health.py

from grpcio_health.v1 import health, health_pb2, health_pb2_grpc

def register_health_service(server: grpc.aio.Server) -> health.aio.HealthServicer:
    """Register standard gRPC health service on a server.

    Returns the servicer so callers can update service status.
    """
    servicer = health.aio.HealthServicer()
    health_pb2_grpc.add_HealthServicer_to_server(servicer, server)
    # Overall server health
    await servicer.set("", health_pb2.HealthCheckResponse.SERVING)
    return servicer

async def set_serving(servicer, service_name: str = "") -> None:
    await servicer.set(service_name, health_pb2.HealthCheckResponse.SERVING)

async def set_not_serving(servicer, service_name: str = "") -> None:
    await servicer.set(service_name, health_pb2.HealthCheckResponse.NOT_SERVING)
```

**Exports**: Add to `contextcore/__init__.py` and `__all__`.

**Dependency**: Add `grpcio-health-checking` to contextcore's dependencies.

### 3.2 Wire Health into Each gRPC Service

For each service `serve()` function:

```python
from contextcore.health import register_health_service, set_serving, set_not_serving

async def serve(...):
    server = grpc.aio.server(...)
    # ... register servicers ...

    # Health check
    health_servicer = await register_health_service(server)

    # Start
    server.add_insecure_port(...)
    await server.start()

    # Mark ready AFTER dependency checks pass
    await _check_dependencies()
    await set_serving(health_servicer, "brain.BrainService")

    # Graceful shutdown
    async def _shutdown():
        await set_not_serving(health_servicer)
        await server.stop(grace=10)  # 10s drain

    loop = asyncio.get_event_loop()
    loop.add_signal_handler(signal.SIGTERM, lambda: asyncio.ensure_future(_shutdown()))

    await server.wait_for_termination()
```

**Per-service dependency checks**:

| Service | `_check_dependencies()` |
|---------|------------------------|
| Brain | `SELECT 1` on Postgres |
| Router | Brain gRPC ping, Redis PING |
| Zero | — (stateless, always ready) |
| Worker | Brain gRPC ping, Temporal health |
| View | Brain gRPC ping, Django DB check |

### 3.3 Django Health Endpoint (Commerce, View)

```python
# core/views.py or health/views.py

from django.http import JsonResponse
from django.db import connection

def health_check(request):
    """Liveness probe — is the process alive?"""
    return JsonResponse({"status": "ok"})

def readiness_check(request):
    """Readiness probe — can we serve traffic?"""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return JsonResponse({"status": "ready"})
    except Exception as e:
        return JsonResponse({"status": "not_ready", "error": str(e)}, status=503)
```

URL config: `/healthz/live` and `/healthz/ready`.

### 3.4 Docker Compose Health Checks

```yaml
services:
  brain:
    healthcheck:
      test: ["CMD", "grpc_health_probe", "-addr=:50051"]
      interval: 10s
      timeout: 5s
      retries: 3
      start_period: 15s

  router:
    healthcheck:
      test: ["CMD", "grpc_health_probe", "-addr=:50052"]
      interval: 10s
      timeout: 5s
      retries: 3
      start_period: 20s
    depends_on:
      brain:
        condition: service_healthy

  commerce:
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/healthz/live"]
      interval: 10s
      timeout: 5s
      retries: 3
```

**Note**: `grpc_health_probe` binary must be added to service Dockerfiles.

### 3.5 Kubernetes Manifests (Future — When Ready to Deploy)

Template for gRPC services:

```yaml
livenessProbe:
  grpc:
    port: 50051
  initialDelaySeconds: 10
  periodSeconds: 15
  failureThreshold: 3

readinessProbe:
  grpc:
    port: 50051
  initialDelaySeconds: 5
  periodSeconds: 10
  failureThreshold: 2

startupProbe:
  grpc:
    port: 50051
  initialDelaySeconds: 5
  periodSeconds: 5
  failureThreshold: 12  # 60s max startup
```

Template for Django services:

```yaml
livenessProbe:
  httpGet:
    path: /healthz/live
    port: 8000
  initialDelaySeconds: 10
  periodSeconds: 15

readinessProbe:
  httpGet:
    path: /healthz/ready
    port: 8000
  initialDelaySeconds: 5
  periodSeconds: 10
```

### 3.6 Graceful Shutdown

All services must handle `SIGTERM`:

1. Set health to `NOT_SERVING` (K8s stops routing traffic)
2. Wait for in-flight requests to complete (grace period: 10s)
3. Close DB connections, gRPC channels
4. Exit 0

```python
# Pattern for all gRPC services:
async def _graceful_shutdown(server, health_servicer):
    logger.info("SIGTERM received, draining...")
    await set_not_serving(health_servicer)
    await server.stop(grace=10)
    logger.info("Server stopped gracefully")
```

K8s `terminationGracePeriodSeconds: 30` (> grace period).

---

## 4. Implementation Order

### Phase 1: Core SDK + Brain (Day 1)
- [ ] Add `grpcio-health-checking` to contextcore dependencies
- [ ] Create `contextcore/health.py` with `register_health_service()`, `set_serving()`, `set_not_serving()`
- [ ] Export from `contextcore/__init__.py`
- [ ] Wire into Brain's `serve()` — health + graceful shutdown + Postgres check
- [ ] Add `grpc_health_probe` to Brain Dockerfile
- [ ] Tests: health responds SERVING after start, NOT_SERVING after shutdown signal

### Phase 2: All gRPC Services (Day 2)
- [ ] Wire into Router's `serve()` — health + Brain/Redis dependency checks
- [ ] Wire into Zero's `serve()` — health (no deps, always ready)
- [ ] Wire into Worker's `serve()` — health + Brain/Temporal checks
- [ ] Wire into View's gRPC server — health + Brain check
- [ ] Add `grpc_health_probe` to all service Dockerfiles

### Phase 3: Django Services (Day 2)
- [ ] Add `/healthz/live` and `/healthz/ready` endpoints to Commerce
- [ ] Add `/healthz/live` and `/healthz/ready` endpoints to View (Django side)
- [ ] Tests for both endpoints

### Phase 4: Docker Compose (Day 3)
- [ ] Add `healthcheck` to every service in `docker-compose.yml`
- [ ] Add `depends_on: condition: service_healthy` for dependency ordering
- [ ] Verify: `docker compose up` starts services in correct order

### Phase 5: Kubernetes Manifests (When Deploying)
- [ ] Create K8s deployment manifests with probes per service
- [ ] Set `terminationGracePeriodSeconds: 30`
- [ ] Verify rolling update behavior (zero-downtime)

---

## 5. Definition of Done

- [ ] Every gRPC service responds to `grpc.health.v1.Health/Check`
- [ ] Every Django service has `/healthz/live` and `/healthz/ready` endpoints
- [ ] Every service handles `SIGTERM` gracefully (drain → stop)
- [ ] Docker Compose uses `healthcheck` for all services
- [ ] Service start order respects dependencies via `depends_on: condition: service_healthy`
- [ ] Health probes are skipped by security interceptors (`skip_methods` already has `grpc.health.v1.Health`)
- [ ] All existing tests pass
