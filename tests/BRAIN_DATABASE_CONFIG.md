# Brain Database Configuration

## Де задається яку PostgreSQL використовує Brain?

### 1. Environment Variable: `BRAIN_DATABASE_URL`

Brain читає `BRAIN_DATABASE_URL` з environment variables:

```python
# contextbrain/src/contextbrain/service/brain_service.py
def __init__(self):
    dsn = os.getenv("BRAIN_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not dsn:
        raise RuntimeError(
            "BRAIN_DATABASE_URL or DATABASE_URL must be set. "
            "Example: postgresql://brain:brain_dev@localhost:5433/brain"
        )
    self.storage = PostgresKnowledgeStore(dsn=dsn)
```

### 2. Джерела конфігурації (в порядку пріоритету):

1. **Environment variable** `BRAIN_DATABASE_URL` (найвищий пріоритет)
2. **Fallback** до `DATABASE_URL` якщо `BRAIN_DATABASE_URL` не встановлено
3. **.env файл** в проекті (завантажується через `dotenv`)

### 3. Де встановлюється:

#### Для спільного Brain (за замовчуванням):
```bash
# projects/traverse/.env
BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5432/contextunity
```

#### Для NSZU Brain (окремий екземпляр):
```bash
# projects/nszu_report_analyst/.env
BRAIN_DATABASE_URL=postgresql://nszu:nszu_local@localhost:5433/nszu
BRAIN_PORT=50053  # Окремий порт для NSZU Brain
```

### 4. Як працює в скрипті:

```bash
# start_brain() функція:
# 1. Перевіряє чи є project-specific .env
# 2. Завантажує BRAIN_DATABASE_URL з .env
# 3. Якщо немає - використовує дефолтне значення
```

---

## Схема конфігурації

```
┌─────────────────────────────────────────────────────────┐
│  Brain Service Startup                                  │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  1. Перевірка project-specific .env                    │
│     (для nszu: projects/nszu_report_analyst/.env)      │
│                                                         │
│  2. Завантаження BRAIN_DATABASE_URL                    │
│     - З .env файлу (якщо є)                            │
│     - Або з environment variable                        │
│     - Або fallback до DATABASE_URL                      │
│                                                         │
│  3. Створення PostgresKnowledgeStore(dsn=...)          │
│                                                         │
│  4. Connection pool з schema isolation                 │
│     (BRAIN_SCHEMA=brain за замовчуванням)              │
│                                                         │
└─────────────────────────────────────────────────────────┘
```

---

## Приклади конфігурації

### Спільний Brain (для всіх проектів крім nszu):

```bash
# projects/traverse/.env
BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5432/contextunity
BRAIN_PORT=50051
BRAIN_SCHEMA=brain
```

### NSZU Brain (окремий екземпляр):

```bash
# projects/nszu_report_analyst/.env
BRAIN_DATABASE_URL=postgresql://nszu:nszu_local@localhost:5433/nszu
BRAIN_PORT=50053
BRAIN_SCHEMA=brain
```

### PinkPony (використовує спільний Brain):

```bash
# projects/pinkpony/.env
# Не потрібно BRAIN_DATABASE_URL - використовує спільний Brain
CONTEXT_BRAIN_URL=localhost:50051  # Підключається до спільного Brain
```

---

## Schema Isolation

Brain підтримує schema isolation для unified database:

```python
# contextbrain/src/contextbrain/storage/postgres/store/base.py
async def _configure_connection(self, conn):
    """Configure each connection from the pool.
    
    Sets the search_path to use Brain schema + public (for extensions).
    This ensures schema isolation in unified database deployments.
    """
    await conn.execute(f"SET search_path TO {self._schema}, public")
```

**BRAIN_SCHEMA** (за замовчуванням: `brain`) використовується для ізоляції таблиць в одній БД.

---

## Перевірка конфігурації

```bash
# Перевірити яку БД використовує Brain
ps aux | grep "contextbrain.service" | grep -o "BRAIN_DATABASE_URL=[^ ]*"

# Або перевірити в логах
tail -f /tmp/brain.log | grep -i database

# Перевірити підключення
psql $BRAIN_DATABASE_URL -c "SELECT current_database(), current_schema();"
```
