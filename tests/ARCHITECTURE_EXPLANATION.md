# Пояснення Архітектури ContextUnity

## Проблема з поточним скриптом

**Поточна ситуація (неправильно):**
```bash
./scripts/start_contextunity_services.sh infrastructure pinkpony  # ❌ Запускає інфраструктуру для pinkpony
./scripts/start_contextunity_services.sh brain nszu_report_analyst  # ❌ Запускає Brain для nszu
```

**Проблема:** Brain, Router, Worker - це СПІЛЬНІ сервіси, які мають бути запущені ОДИН РАЗ і використовуватися всіма проектами. Зараз вони запускаються окремо для кожного проекту.

---

## Правильна Архітектура

### 1. **Інфраструктурні сервіси (СПІЛЬНІ для всіх проектів)**

Ці сервіси запускаються **ОДИН РАЗ** і використовуються всіма проектами:

- **ContextBrain** (`:50051`) - Knowledge store, завжди доступний
- **ContextRouter** (`:50050`) - Agent orchestration, завжди активний
- **ContextWorker** (`:50052`) - Workflow execution, завжди доступний

**Властивості:**
- Один екземпляр на всі проекти
- Використовують `tenant_id` для ізоляції даних
- Доступні через Tailscale в production
- Локально доступні на `localhost:50051/50050/50052`

### 2. **Локальна інфраструктура (може бути спільна або окрема)**

Ці сервіси можуть бути:
- **Спільні** - один PostgreSQL/Redis/Temporal для всіх проектів
- **Окремі** - кожен проект має свій PostgreSQL/Redis

**Варіанти:**
- **Traverse** - має повну інфраструктуру (PostgreSQL, Redis, Temporal)
- **PinkPony** - має тільки PostgreSQL для Brain storage
- **NSZU** - має тільки PostgreSQL для проекту

---

## Як має працювати скрипт

### Правильне використання:

```bash
# 1. Запустити СПІЛЬНІ інфраструктурні сервіси (один раз)
./scripts/start_contextunity_services.sh services

# 2. Запустити локальну інфраструктуру для конкретного проекту
./scripts/start_contextunity_services.sh infrastructure traverse
./scripts/start_contextunity_services.sh infrastructure pinkpony

# 3. Або все разом (сервіси + інфраструктура для проекту)
./scripts/start_contextunity_services.sh all traverse
```

### Структура команд:

```
services          → Brain, Router, Worker (спільні, не залежать від проекту)
infrastructure    → PostgreSQL, Redis, Temporal (може бути специфічна для проекту)
all [project]     → services + infrastructure для проекту
status            → перевірка статусу всіх сервісів
```

---

## Візуалізація

```
┌─────────────────────────────────────────────────────────┐
│         СПІЛЬНІ ІНФРАСТРУКТУРНІ СЕРВІСИ                 │
│         (запускаються один раз)                         │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  Brain :50051  │  Router :50050  │  Worker :50052     │
│                                                         │
│  └─────────────┴──────────────┴──────────────┘        │
│              │                                           │
│              │ Використовуються всіма проектами         │
│              │ (ізоляція через tenant_id)               │
│              │                                           │
└──────────────┼───────────────────────────────────────────┘
               │
               │
┌──────────────┼───────────────────────────────────────────┐
│              │  ЛОКАЛЬНА ІНФРАСТРУКТУРА                 │
│              │  (може бути спільна або окрема)          │
├──────────────┼───────────────────────────────────────────┤
│              │                                           │
│  ┌───────────▼──────────┐  ┌───────────▼──────────┐   │
│  │  Traverse Project    │  │  PinkPony Project    │   │
│  │                      │  │                      │   │
│  │  - PostgreSQL        │  │  - PostgreSQL        │   │
│  │  - Redis             │  │                      │   │
│  │  - Temporal          │  │                      │   │
│  └──────────────────────┘  └──────────────────────┘   │
│                                                         │
└─────────────────────────────────────────────────────────┘
```

---

## Приклади використання

### Сценарій 1: Розробка одного проекту (traverse)

```bash
# Запустити все для traverse
./scripts/start_contextunity_services.sh all traverse
```

Це запустить:
- ✅ Brain, Router, Worker (спільні)
- ✅ PostgreSQL, Redis, Temporal (для traverse)

### Сценарій 2: Розробка кількох проектів одночасно

```bash
# 1. Запустити спільні сервіси (один раз)
./scripts/start_contextunity_services.sh services

# 2. Запустити інфраструктуру для кожного проекту
./scripts/start_contextunity_services.sh infrastructure traverse
./scripts/start_contextunity_services.sh infrastructure pinkpony
```

### Сценарій 3: Тільки спільні сервіси (інфраструктура вже запущена)

```bash
# Якщо PostgreSQL/Redis/Temporal вже запущені
./scripts/start_contextunity_services.sh services
```

---

## Переваги такої архітектури

1. **Ефективність** - Brain/Router/Worker запускаються один раз
2. **Ізоляція** - кожен проект має свій `tenant_id` в Brain
3. **Гнучкість** - проекти можуть мати свою локальну інфраструктуру
4. **Масштабованість** - легко додавати нові проекти
