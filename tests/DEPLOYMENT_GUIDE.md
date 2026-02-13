# ContextUnity Deployment Guide

**Дата:** 2026-02-01  
**Статус:** ✅ READY

---

## Огляд

Цей гайд описує як запустити всі ContextUnity сервіси для тестування та розробки.

---

## Швидкий Старт

### Варіант 1: Автоматичний скрипт (Рекомендовано)

```bash
# Запустити всі сервіси для traverse (за замовчуванням)
./scripts/start_contextunity_services.sh all

# Або для конкретного проекту:
./scripts/start_contextunity_services.sh all traverse           # traverse
./scripts/start_contextunity_services.sh all pinkpony           # pinkpony
./scripts/start_contextunity_services.sh all nszu_report_analyst # nszu

# Або окремо:
./scripts/start_contextunity_services.sh infrastructure [project]  # PostgreSQL, Redis, Temporal
./scripts/start_contextunity_services.sh brain [project]          # Brain gRPC :50051
./scripts/start_contextunity_services.sh router [project]         # Router gRPC :50050
./scripts/start_contextunity_services.sh worker [project]         # Worker gRPC :50052

# Перевірити статус
./scripts/start_contextunity_services.sh status
```

### Варіант 2: Docker Compose (для конкретного проекту)

```bash
# Для traverse проекту
cd projects/traverse
docker compose up -d

# Для pinkpony проекту
cd projects/pinkpony
docker compose up -d

# Для nszu проекту
cd projects/nszu_report_analyst
docker compose up -d
```

**Traverse** запустить:
- PostgreSQL (для Temporal)
- Redis
- Temporal (:7233)
- Brain (:50051)
- Django Commerce (:8000)

**PinkPony** запустить:
- PostgreSQL (:5433) для Brain storage

**NSZU** запустить:
- PostgreSQL (:5433) для проекту

### Варіант 3: Ручний запуск (для розробки)

```bash
# Terminal 1: Infrastructure (виберіть проект)
cd projects/traverse  # або projects/pinkpony, projects/nszu_report_analyst
mise run dev  # або docker compose up -d

# Terminal 2: Brain
cd contextbrain
export BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5432/contextunity
export BRAIN_PORT=50051
export REDIS_URL=redis://localhost:6379/0
uv run python -m contextbrain.service

# Terminal 3: Router
cd contextrouter
export ROUTER_PORT=50050
export CONTEXT_BRAIN_URL=localhost:50051
export REDIS_URL=redis://localhost:6379/0
uv run contextrouter serve

# Terminal 4: Worker
cd contextworker
export WORKER_PORT=50052
export TEMPORAL_HOST=localhost:7233
export CONTEXT_BRAIN_URL=localhost:50051
export REDIS_URL=redis://localhost:6379/0
uv run python -m contextworker.service
```

---

## Порти Сервісів

| Сервіс | Порт | Опис |
|--------|------|------|
| Brain | 50051 | gRPC service для knowledge storage |
| Router | 50050 | gRPC service для agent orchestration |
| Worker | 50052 | gRPC service для workflow triggers |
| Temporal | 7233 | Temporal gRPC API |
| Temporal UI | 8233 | Web UI для Temporal |
| Redis | 6379 | Shared cache та checkpointing |
| PostgreSQL | 5432 | Database (для Temporal та app data) |

---

## Конфігурація

### Environment Variables

Створіть `.env` файл в `projects/traverse/`:

```bash
# Database
DATABASE_URL=postgresql://contextunity:contextunity@localhost:5432/contextunity
BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5432/contextunity

# Redis
REDIS_URL=redis://localhost:6379/0

# Temporal
TEMPORAL_HOST=localhost:7233

# Service Ports
BRAIN_PORT=50051
ROUTER_PORT=50050
WORKER_PORT=50052

# Service URLs
CONTEXT_BRAIN_URL=localhost:50051
CONTEXT_ROUTER_URL=localhost:50050
CONTEXT_WORKER_URL=localhost:50052
```

---

## Перевірка Статусу

### Через скрипт:
```bash
./scripts/start_contextunity_services.sh status
```

### Вручну:
```bash
# Перевірити порти
lsof -i :50051  # Brain
lsof -i :50050  # Router
lsof -i :50052  # Worker
lsof -i :7233   # Temporal

# Перевірити Docker сервіси
cd projects/traverse
docker compose ps
```

---

## Логи

### Автоматичний скрипт:
```bash
tail -f /tmp/brain.log   # Brain logs
tail -f /tmp/router.log  # Router logs
tail -f /tmp/worker.log  # Worker logs
```

### Docker Compose:
```bash
cd projects/traverse
docker compose logs -f brain
docker compose logs -f router
docker compose logs -f worker
```

---

## Зупинка Сервісів

### Автоматичний скрипт:
```bash
kill $(cat /tmp/brain.pid)    # Stop Brain
kill $(cat /tmp/router.pid)   # Stop Router
kill $(cat /tmp/worker.pid)   # Stop Worker
cd projects/traverse && docker compose down  # Stop infrastructure
```

### Docker Compose:
```bash
cd projects/traverse
docker compose down
```

---

## Тестування

Після запуску всіх сервісів, запустіть тести:

```bash
cd contextcore
export PYTHONPATH="contextcore/src:contextrouter/src:contextbrain/src:contextworker/src:$PYTHONPATH"
uv run pytest ../tests/phase3_test_*.py -v
```

---

## Troubleshooting

### Порт вже зайнятий

```bash
# Знайти процес
lsof -i :50051

# Зупинити процес
kill -9 <PID>
```

### Worker не може підключитися до Temporal

```bash
# Перевірити що Temporal запущений
docker compose ps | grep temporal

# Перевірити логи
docker compose logs temporal
```

### Brain не може підключитися до PostgreSQL

```bash
# Перевірити DATABASE_URL
echo $BRAIN_DATABASE_URL

# Перевірити що PostgreSQL запущений
docker compose ps | grep postgres

# Перевірити підключення
psql $BRAIN_DATABASE_URL -c "SELECT 1"
```

---

## Production Deployment

Для production використовуйте:
- Kubernetes/Docker Swarm для оркестрації
- Tailscale для secure networking
- Cloudflare Tunnel для public access
- PostgreSQL з replication
- Redis Cluster для high availability

Детальніше: `plans/net/infrastructure-architecture.md`
