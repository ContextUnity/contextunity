# Відповіді на Питання про Інфраструктуру

## 1. Чи спільна інфраструктура запускає View?

**Відповідь: НІ, ContextView - це окремий сервіс.**

ContextView **НЕ** запускається автоматично з інфраструктурою. Це окремий Django сервіс для моніторингу, який потрібно запускати окремо:

```bash
# Запустити ContextView окремо
./scripts/start_contextunity_services.sh view
```

**Чому окремо?**
- ContextView - це dashboard для моніторингу, не критична інфраструктура
- Може бути запущений тільки коли потрібен моніторинг
- Використовує спільні сервіси (Brain, Router, Worker) через gRPC

---

## 2. Чи всі проекти можуть запускатись з новою інфраструктурою?

**Відповідь: ТАК, всі проекти підтримуються.**

### Traverse
```bash
./scripts/start_contextunity_services.sh all traverse
```
- ✅ Використовує спільний Brain (`:50051`)
- ✅ Має повну інфраструктуру (PostgreSQL, Redis, Temporal)

### NSZU Report Analyst
```bash
./scripts/start_contextunity_services.sh all nszu_report_analyst
```
- ✅ Може мати свій Brain (`:50053`) або використовувати спільний
- ✅ Має свою PostgreSQL (`:5433`)

### PinkPony
```bash
./scripts/start_contextunity_services.sh all pinkpony
```
- ✅ Використовує спільний Brain (`:50051`)
- ✅ Має свою PostgreSQL для Brain storage (`:5433`)

### Інші проекти
```bash
# Спочатку спільні сервіси
./scripts/start_contextunity_services.sh services

# Потім інфраструктура (якщо потрібна)
./scripts/start_contextunity_services.sh infrastructure traverse
```
- ✅ Всі використовують спільні сервіси (Brain, Router, Worker)

---

## 3. Варіант - для ContextMed (nszu) brain може бути свій екземпляр

**Відповідь: ТАК, підтримується!**

NSZU може мати свій окремий Brain екземпляр:

### Конфігурація:

```bash
# projects/nszu_report_analyst/.env
BRAIN_DATABASE_URL=postgresql://nszu:nszu_local@localhost:5433/nszu
BRAIN_PORT=50053  # Окремий порт для NSZU Brain
```

### Запуск:

```bash
# Запустити з окремим Brain для NSZU
./scripts/start_contextunity_services.sh all nszu_report_analyst
```

Скрипт автоматично:
1. Перевіряє чи є `BRAIN_PORT=50053` в `.env`
2. Запускає окремий Brain на порту `:50053`
3. Використовує БД `nszu` на порту `:5433`

### Як це працює:

```bash
# start_brain() функція перевіряє:
if [ "$PROJECT" = "nszu_report_analyst" ]; then
    # Завантажує .env з projects/nszu_report_analyst/.env
    # Використовує BRAIN_PORT=50053
    # Використовує BRAIN_DATABASE_URL з .env
fi
```

---

## 4. Де задається яку PostgreSQL використовує Brain?

**Відповідь: Environment Variable `BRAIN_DATABASE_URL`**

### Джерела (в порядку пріоритету):

1. **Environment Variable** (найвищий пріоритет)
   ```bash
   export BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5432/contextunity
   ```

2. **.env файл в проекті**
   ```bash
   # projects/traverse/.env
   BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5432/contextunity
   
   # projects/nszu_report_analyst/.env
   BRAIN_DATABASE_URL=postgresql://nszu:nszu_local@localhost:5433/nszu
   ```

3. **Fallback до DATABASE_URL**
   Якщо `BRAIN_DATABASE_URL` не встановлено, Brain використовує `DATABASE_URL`.

4. **Дефолтне значення в скрипті**
   Якщо нічого не встановлено, скрипт створює мінімальний `.env` з дефолтами.

### Де читається:

```python
# contextbrain/src/contextbrain/service/brain_service.py
def __init__(self):
    dsn = os.getenv("BRAIN_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not dsn:
        raise RuntimeError("BRAIN_DATABASE_URL or DATABASE_URL must be set")
    self.storage = PostgresKnowledgeStore(dsn=dsn)
```

### Як скрипт завантажує:

```bash
# start_brain() функція:
# 1. Перевіряє чи є project-specific .env
if [ -f "$CU_ROOT/projects/nszu_report_analyst/.env" ]; then
    source "$CU_ROOT/projects/nszu_report_analyst/.env"  # Завантажує BRAIN_DATABASE_URL
fi

# 2. Використовує завантажене значення або дефолт
export BRAIN_DATABASE_URL="${BRAIN_DATABASE_URL:-postgresql://brain:brain_dev@localhost:5432/contextunity}"
```

---

## Підсумок

### Спільна інфраструктура:
- ✅ Brain, Router, Worker - спільні для всіх проектів
- ✅ ContextView - окремий сервіс (команда `view`)
- ✅ PostgreSQL, Redis, Temporal - можуть бути спільні або окремі

### NSZU спеціальний випадок:
- ✅ Може мати свій Brain (`:50053`)
- ✅ Використовує свою PostgreSQL (`:5433`)
- ✅ Конфігурація через `projects/nszu_report_analyst/.env`

### Конфігурація Brain:
- ✅ `BRAIN_DATABASE_URL` з .env файлу проекту
- ✅ Автоматичне завантаження при запуску
- ✅ Підтримка project-specific конфігурації
