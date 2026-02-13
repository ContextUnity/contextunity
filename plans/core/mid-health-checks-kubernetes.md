# Health Checks для Kubernetes Readiness

**Status:** READY
**Complexity:** MID
**Estimate:** 2-4 години

## Опис

Додати стандартні health check endpoints для всіх сервісів екосистеми ContextUnity для інтеграції з Kubernetes liveness/readiness probes.

## Залежності

- Жодних

## Специфікація

### Endpoints

Кожен сервіс повинен експонувати:

| Endpoint | Призначення | Відповідь |
|----------|-------------|-----------|
| `GET /health` | Liveness probe | `{"status": "ok"}` |
| `GET /ready` | Readiness probe | `{"status": "ready", "checks": {...}}` |

### Readiness Checks по Сервісах

#### ContextRouter (FastAPI)
```python
# src/contextrouter/api/health.py
from fastapi import APIRouter

router = APIRouter()

@router.get("/health")
async def health():
    return {"status": "ok"}

@router.get("/ready")
async def ready():
    checks = {
        "database": await check_postgres(),
        "redis": await check_redis(),
        "brain_grpc": await check_brain_connection(),
    }
    all_ok = all(c["ok"] for c in checks.values())
    return {"status": "ready" if all_ok else "degraded", "checks": checks}
```

#### ContextBrain (gRPC)
Додати HTTP sidecar або gRPC Health Checking Protocol:
```python
# Варіант 1: gRPC Health
from grpc_health.v1 import health_pb2, health_pb2_grpc

class HealthServicer(health_pb2_grpc.HealthServicer):
    async def Check(self, request, context):
        return health_pb2.HealthCheckResponse(
            status=health_pb2.HealthCheckResponse.SERVING
        )
```

#### ContextCommerce (Django)
```python
# src/core/views.py
from django.http import JsonResponse
from django.db import connection

def health(request):
    return JsonResponse({"status": "ok"})

def ready(request):
    try:
        connection.ensure_connection()
        db_ok = True
    except Exception:
        db_ok = False
    
    return JsonResponse({
        "status": "ready" if db_ok else "degraded",
        "checks": {"database": {"ok": db_ok}}
    })
```

#### ContextWorker (Daemon)
```python
# Expose simple HTTP via aiohttp or add to existing service
async def health_handler(request):
    return web.json_response({"status": "ok"})
```

## Kubernetes Manifests

```yaml
livenessProbe:
  httpGet:
    path: /health
    port: 8080
  initialDelaySeconds: 10
  periodSeconds: 5

readinessProbe:
  httpGet:
    path: /ready
    port: 8080
  initialDelaySeconds: 5
  periodSeconds: 10
```

## Тестування

1. `curl http://localhost:8080/health` → 200 OK
2. `curl http://localhost:8080/ready` → 200 з деталями
3. Зупинити PostgreSQL → `/ready` повертає `{"status": "degraded"}`

## Checklist

- [ ] ContextRouter: `/health`, `/ready`
- [ ] ContextBrain: gRPC Health або HTTP sidecar
- [ ] ContextCommerce: Django views
- [ ] ContextWorker: HTTP endpoint
- [ ] Kubernetes manifests оновлено
- [ ] Документація в README
