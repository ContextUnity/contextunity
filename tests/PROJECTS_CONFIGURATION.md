# Конфігурація Проектів ContextUnity

## Огляд

Цей документ описує як кожен проект налаштований для роботи з ContextUnity інфраструктурою.

---

## Архітектура

### Спільні сервіси (запускаються один раз)

- **Brain** (`:50051`) - спільний для всіх проектів
  - **Виняток**: NSZU може мати свій Brain (`:50053`)
- **Router** (`:50050`) - спільний для всіх проектів
- **Worker** (`:50052`) - спільний для всіх проектів
- **ContextView** (`:8000`) - dashboard для моніторингу (опціонально)

### Локальна інфраструктура (може бути специфічна для проекту)

- **PostgreSQL** - може бути спільна або окрема
- **Redis** - зазвичай спільна
- **Temporal** - може бути спільна або окрема

---

## Проекти

### 1. Traverse (e-commerce)

**Інфраструктура:**
- PostgreSQL (`:5432`) - спільна БД `contextunity`
- Redis (`:6379`) - спільний
- Temporal (`:7233`) - спільний

**Brain:**
- Використовує спільний Brain (`:50051`)
- `BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5432/contextunity`

**Запуск:**
```bash
./scripts/start_contextunity_services.sh all traverse
```

---

### 2. NSZU Report Analyst (ContextMed)

**Інфраструктура:**
- PostgreSQL (`:5433`) - окрема БД `nszu`
- Може мати свій Brain екземпляр (`:50053`)

**Brain:**
- **Варіант A**: Використовує спільний Brain (`:50051`)
- **Варіант B**: Свій Brain екземпляр (`:50053`) з БД `nszu`
  - `BRAIN_DATABASE_URL=postgresql://nszu:nszu_local@localhost:5433/nszu`
  - `BRAIN_PORT=50053`

**Запуск:**
```bash
# З окремим Brain
./scripts/start_contextunity_services.sh all nszu_report_analyst

# Або зі спільним Brain (якщо не встановлено BRAIN_PORT=50053)
./scripts/start_contextunity_services.sh services
./scripts/start_contextunity_services.sh infrastructure nszu_report_analyst
```

**Конфігурація:**
```bash
# projects/nszu_report_analyst/.env
BRAIN_DATABASE_URL=postgresql://nszu:nszu_local@localhost:5433/nszu
BRAIN_PORT=50053  # Для окремого Brain
# АБО
CONTEXT_BRAIN_URL=localhost:50051  # Для спільного Brain
```

---

### 3. PinkPony (news agency)

**Інфраструктура:**
- PostgreSQL (`:5433`) - окрема БД `brain` для Brain storage
- Temporal - локально через `temporal server start-dev`

**Brain:**
- Використовує спільний Brain (`:50051`)
- Але має свій PostgreSQL для Brain storage (`:5433`)

**Запуск:**
```bash
./scripts/start_contextunity_services.sh all pinkpony
```

**Конфігурація:**
```bash
# projects/pinkpony/.env
BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5433/brain
CONTEXT_BRAIN_URL=localhost:50051
```

---

### 4. Інші проекти

**Command-PM, Ethical Stylist, Second Brain, Values in Action:**

Всі використовують:
- Спільний Brain (`:50051`)
- Спільний Router (`:50050`)
- Спільний Worker (`:50052`)
- Спільну інфраструктуру (якщо доступна)

**Запуск:**
```bash
# Спочатку запустити спільні сервіси
./scripts/start_contextunity_services.sh services

# Потім запустити інфраструктуру (якщо потрібна)
./scripts/start_contextunity_services.sh infrastructure traverse
```

---

## ContextView Dashboard

**Окремий сервіс** для моніторингу та управління:

- **Порт**: `:8000`
- **URL**: `http://localhost:8000`
- **База даних**: Використовує спільну БД `contextunity` (тільки для Agent configs)
- **Джерело даних**: Читає з Brain через gRPC, кешує в Redis

**Запуск:**
```bash
./scripts/start_contextunity_services.sh view
```

**Конфігурація:**
```bash
# contextview/.env або projects/traverse/.env
DATABASE_URL=postgresql://contextunity:contextunity@localhost:5432/contextunity
CONTEXT_BRAIN_URL=localhost:50051
CONTEXT_ROUTER_URL=localhost:50050
CONTEXT_WORKER_URL=localhost:50052
REDIS_URL=redis://localhost:6379/0
```

---

## Де задається BRAIN_DATABASE_URL?

### 1. Environment Variable (найвищий пріоритет)

```bash
export BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5432/contextunity
```

### 2. .env файл в проекті

```bash
# projects/traverse/.env
BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5432/contextunity

# projects/nszu_report_analyst/.env
BRAIN_DATABASE_URL=postgresql://nszu:nszu_local@localhost:5433/nszu
```

### 3. Fallback до DATABASE_URL

Якщо `BRAIN_DATABASE_URL` не встановлено, Brain використовує `DATABASE_URL`.

### 4. Дефолтне значення в скрипті

Якщо нічого не встановлено, скрипт створює мінімальний `.env` з дефолтними значеннями.

---

## Перевірка конфігурації

### Перевірити яку БД використовує Brain:

```bash
# Перевірити процес
ps aux | grep "contextbrain.service" | grep -o "BRAIN_DATABASE_URL=[^ ]*"

# Перевірити логи
tail -f /tmp/brain.log | grep -i database

# Перевірити підключення
psql $BRAIN_DATABASE_URL -c "SELECT current_database();"
```

### Перевірити статус всіх сервісів:

```bash
./scripts/start_contextunity_services.sh status
```

---

## Схема підключень

```
┌─────────────────────────────────────────────────────────┐
│  СПІЛЬНІ СЕРВІСИ                                        │
│  Brain :50051 │ Router :50050 │ Worker :50052          │
│  └─────────────┴──────────────┴──────────────┘         │
│         │ (використовуються всіма проектами)           │
└─────────┼───────────────────────────────────────────────┘
          │
┌─────────┼───────────────────────────────────────────────┐
│         │  ПРОЕКТИ                                      │
│  ┌──────▼──────┐  ┌──────▼──────┐  ┌──────▼──────┐   │
│  │  traverse   │  │  pinkpony   │  │  nszu       │   │
│  │  - PostgreSQL│  │  - PostgreSQL│  │  - PostgreSQL│   │
│  │  - Redis    │  │              │  │  - Brain    │   │
│  │  - Temporal │  │              │  │    :50053   │   │
│  └─────────────┘  └──────────────┘  └─────────────┘   │
│                                                         │
│  ┌─────────────────────────────────────────────────┐  │
│  │  ContextView :8000 (опціонально)                │  │
│  │  - Моніторинг Brain/Router/Worker               │  │
│  │  - Dashboard для агентів                        │  │
│  └─────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────┘
```
