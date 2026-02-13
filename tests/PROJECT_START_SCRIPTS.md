# Project-Specific Startup Scripts

## Огляд

Кожен проект має свій скрипт `start.sh`, який:
1. ✅ Перевіряє чи запущена інфраструктура (PostgreSQL, Redis, Temporal)
2. ✅ Може запустити свій екземпляр всіх сервісів або підключитися до спільних
3. ✅ Адреса сервісів задається через змінні оточення з `.env`

---

## Структура

```
projects/
├── traverse/
│   └── start.sh          # Скрипт запуску для traverse
├── nszu_report_analyst/
│   └── start.sh          # Скрипт запуску для nszu (з окремим Brain)
├── pinkpony/
│   └── start.sh          # Скрипт запуску для pinkpony
└── ...

scripts/
└── project_start_template.sh  # Шаблонний скрипт (функції для всіх проектів)
```

---

## Використання

### Базове використання:

```bash
# В директорії проекту
cd projects/traverse
./start.sh all
```

### Команди:

```bash
./start.sh infrastructure  # Запустити інфраструктуру (PostgreSQL, Redis, Temporal)
./start.sh brain          # Запустити локальний Brain
./start.sh router         # Запустити локальний Router
./start.sh worker         # Запустити локальний Worker
./start.sh all            # Запустити інфраструктуру + сервіси
./start.sh status         # Перевірити статус
```

---

## Конфігурація через .env

### Використання спільних сервісів (за замовчуванням):

```bash
# projects/traverse/.env
CONTEXT_BRAIN_URL=localhost:50051    # Підключитися до спільного Brain
CONTEXT_ROUTER_URL=localhost:50050   # Підключитися до спільного Router
CONTEXT_WORKER_URL=localhost:50052   # Підключитися до спільного Worker
```

### Запуск власних екземплярів сервісів:

```bash
# projects/traverse/.env
START_LOCAL_SERVICES=true            # Запускати власні екземпляри
BRAIN_PORT=50051                     # Порт для локального Brain
ROUTER_PORT=50050                    # Порт для локального Router
WORKER_PORT=50052                    # Порт для локального Worker
BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5432/contextunity
```

### NSZU з окремим Brain:

```bash
# projects/nszu_report_analyst/.env
START_LOCAL_SERVICES=true            # Запускати власні екземпляри
BRAIN_PORT=50053                     # Окремий порт для NSZU Brain
BRAIN_DATABASE_URL=postgresql://nszu:nszu_local@localhost:5433/nszu
CONTEXT_ROUTER_URL=localhost:50050   # Використовувати спільний Router
CONTEXT_WORKER_URL=localhost:50052   # Використовувати спільний Worker
```

---

## Як працює

### 1. Перевірка інфраструктури

Скрипт автоматично перевіряє доступність:
- ✅ PostgreSQL (з `DATABASE_URL`)
- ✅ Redis (з `REDIS_URL`)
- ✅ Temporal (з `TEMPORAL_HOST`)

Якщо інфраструктура не запущена, скрипт пропонує запустити її.

### 2. Запуск сервісів

**Якщо `START_LOCAL_SERVICES=true`:**
- Запускає власні екземпляри Brain/Router/Worker
- Використовує порти з `BRAIN_PORT`, `ROUTER_PORT`, `WORKER_PORT`
- Логи зберігаються в `/tmp/brain-{project}.log`

**Якщо `START_LOCAL_SERVICES=false` (за замовчуванням):**
- Підключається до спільних сервісів
- Використовує адреси з `CONTEXT_BRAIN_URL`, `CONTEXT_ROUTER_URL`, `CONTEXT_WORKER_URL`

### 3. Адреси сервісів

Адреси читаються з `.env` в такому порядку:
1. `CONTEXT_BRAIN_URL` (або `BRAIN_URL`)
2. `CONTEXT_ROUTER_URL` (або `ROUTER_URL`)
3. `CONTEXT_WORKER_URL` (або `WORKER_URL`)

---

## Приклади

### Traverse (використовує спільні сервіси):

```bash
cd projects/traverse

# .env
CONTEXT_BRAIN_URL=localhost:50051
CONTEXT_ROUTER_URL=localhost:50050
CONTEXT_WORKER_URL=localhost:50052

# Запуск
./start.sh all
```

### NSZU (з власним Brain):

```bash
cd projects/nszu_report_analyst

# .env
START_LOCAL_SERVICES=true
BRAIN_PORT=50053
BRAIN_DATABASE_URL=postgresql://nszu:nszu_local@localhost:5433/nszu
CONTEXT_ROUTER_URL=localhost:50050
CONTEXT_WORKER_URL=localhost:50052

# Запуск
./start.sh all
```

### PinkPony (використовує спільні сервіси):

```bash
cd projects/pinkpony

# .env
CONTEXT_BRAIN_URL=localhost:50051
CONTEXT_ROUTER_URL=localhost:50050
CONTEXT_WORKER_URL=localhost:50052

# Запуск
./start.sh all
```

---

## Перевірка статусу

```bash
./start.sh status
```

Показує:
- ✅ Статус Brain/Router/Worker (локальних або спільних)
- ✅ Статус інфраструктури (PostgreSQL, Redis, Temporal)

---

## Зупинка сервісів

```bash
# Зупинити локальні сервіси
kill $(cat /tmp/brain-{project}.pid)    # Brain
kill $(cat /tmp/router-{project}.pid)   # Router
kill $(cat /tmp/worker-{project}.pid)   # Worker

# Зупинити інфраструктуру
cd projects/{project} && docker compose down
```

---

## Переваги

1. **Гнучкість** - кожен проект може мати свою конфігурацію
2. **Ізоляція** - можна запускати окремі екземпляри для тестування
3. **Спільність** - за замовчуванням використовуються спільні сервіси
4. **Простота** - один скрипт на проект, конфігурація через .env
5. **Автоматична перевірка** - скрипт перевіряє доступність інфраструктури
