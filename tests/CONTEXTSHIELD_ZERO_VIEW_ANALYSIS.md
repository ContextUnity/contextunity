# Аналіз ContextShield, ContextZero та ContextView

## 1. Використання ContextShield

### В проектах:

**NSZU Report Analyst (ContextMed):**
- ✅ Використовується для PII masking gateway
- 📁 `projects/nszu_report_analyst/src/contextmed/settings.py` - налаштування
- 🔗 Інтеграція з ContextShield для анонімізації медичних даних

**Інші проекти:**
- ❌ Поки що не використовується (тільки в планах)

### Функціонал:
- **PII Masking Gateway** - маскування персональних даних
- **Prompt Injection Defense** - захист від prompt injection
- **Jailbreak Prevention** - запобігання обходу безпеки
- **Audit Trail** - збереження в ClickHouse/S3

---

## 2. Використання ContextZero

### В проектах:

**Поки що не використовується:**
- ❌ Тільки в планах (`projects/contextzero/contextzero.md`)
- 📋 Планується для SaaS deployment (Cloudflare Workers)

### Функціонал (планується):
- **Privacy Proxy** - проксі для анонімізації
- **PII Redaction** - видалення PII перед LLM
- **Persona Injection** - ін'єкція персон
- **Voice Morphing** - трансформація голосу

---

## 3. ContextView - Infrastructure Monitoring

### Як ContextView визначає сервіси:

**Поточна реалізація:**
1. **Через environment variables:**
   ```python
   # config/settings.py
   CONTEXT_BRAIN_URL = env("CONTEXT_BRAIN_URL")  # localhost:50051
   CONTEXT_ROUTER_URL = env("CONTEXT_ROUTER_URL")  # localhost:50050
   CONTEXT_WORKER_URL = env("CONTEXT_WORKER_URL")  # localhost:50052
   ```

2. **BrainDataClient підключається до одного Brain:**
   ```python
   # src/contextunity/data/brain_client.py
   brain_client = BrainDataClient(
       brain_endpoint=settings.CONTEXT_BRAIN_URL,  # Тільки один endpoint
       redis_url=redis_url,
   )
   ```

3. **AdminService використовує один BrainClient:**
   ```python
   # src/contextunity/service/admin_service.py
   def __init__(self, brain_endpoint: str = "brain.contextunity.ts.net:50051"):
       self.brain_client = BrainDataClient(
           brain_endpoint=brain_endpoint,  # Один endpoint
           redis_url=redis_url,
       )
   ```

**Проблема:** ContextView підтримує тільки **один Brain endpoint** за раз.

---

## 4. Підтримка різних Brain екземплярів

### Поточна ситуація:

❌ **Не підтримується:**
- ContextView може підключитися тільки до одного Brain
- Немає механізму для моніторингу кількох Brain екземплярів
- NSZU Brain (порт 50053) не може бути моніторований одночасно зі спільним Brain

### Варіанти рішення:

#### Варіант A: Multi-Brain Support в BrainDataClient

```python
# src/contextunity/data/brain_client.py
class BrainDataClient:
    def __init__(
        self,
        brain_endpoints: List[str] | str,  # Список або один endpoint
        redis_url: str,
    ):
        if isinstance(brain_endpoints, str):
            brain_endpoints = [brain_endpoints]
        
        self.brain_clients = {
            endpoint: BrainClient(host=endpoint, mode="grpc")
            for endpoint in brain_endpoints
        }
    
    async def get_episodic_events(self, brain_endpoint: str = None, ...):
        # Якщо endpoint не вказано, агрегуємо з усіх
        if brain_endpoint:
            client = self.brain_clients[brain_endpoint]
            return await client.get_episodic_events(...)
        else:
            # Агрегуємо з усіх Brain
            all_events = []
            for endpoint, client in self.brain_clients.items():
                events = await client.get_episodic_events(...)
                all_events.extend(events)
            return all_events
```

#### Варіант B: Service Registry в ContextView

```python
# src/contextunity/models.py
class BrainInstance(models.Model):
    """Реєстр Brain екземплярів для моніторингу."""
    name = models.CharField(max_length=100)  # "shared", "nszu"
    endpoint = models.CharField(max_length=200)  # "localhost:50051"
    project = models.CharField(max_length=100, null=True)  # "traverse", "nszu"
    is_active = models.BooleanField(default=True)
    tenant_id = models.CharField(max_length=100, null=True)
```

#### Варіант C: Configuration через .env

```bash
# contextview/.env
# Список Brain екземплярів (через кому)
CONTEXT_BRAIN_URLS=localhost:50051,localhost:50053

# Або окремо
CONTEXT_BRAIN_SHARED=localhost:50051
CONTEXT_BRAIN_NSZU=localhost:50053
```

---

## 5. Рекомендації

### Для ContextShield:
1. ✅ Додати інтеграцію в `projects/traverse` для e-commerce security
2. ✅ Додати інтеграцію в `projects/pinkpony` для news content filtering
3. ✅ Створити middleware для автоматичного захисту всіх проектів

### Для ContextZero:
1. ⏳ Поки що в планах - не потрібно інтегрувати
2. 📋 Коли буде готовий - інтегрувати в Router для автоматичної анонімізації

### Для ContextView:
1. ✅ **Додати підтримку множинних Brain** через конфігурацію
2. ✅ **Service Registry** для динамічного додавання/видалення Brain
3. ✅ **Dashboard для вибору Brain** - перемикання між різними екземплярами
4. ✅ **Агрегація даних** з кількох Brain для загального моніторингу

---

## 6. План імплементації Multi-Brain Support

### Крок 1: Розширити BrainDataClient

```python
# src/contextunity/data/brain_client.py
class MultiBrainClient:
    """Client для роботи з кількома Brain екземплярами."""
    
    def __init__(self, brain_configs: Dict[str, str], redis_url: str):
        """
        Args:
            brain_configs: {"shared": "localhost:50051", "nszu": "localhost:50053"}
        """
        self.brain_clients = {
            name: BrainDataClient(endpoint, redis_url)
            for name, endpoint in brain_configs.items()
        }
    
    async def get_all_episodic_events(self, ...):
        """Агрегує події з усіх Brain."""
        all_events = []
        for name, client in self.brain_clients.items():
            events = await client.get_episodic_events(...)
            # Додаємо метадані про Brain
            for event in events:
                event["brain_instance"] = name
            all_events.extend(events)
        return sorted(all_events, key=lambda x: x.get("timestamp", 0), reverse=True)
```

### Крок 2: Оновити settings.py

```python
# config/settings.py
# Підтримка множинних Brain
CONTEXT_BRAIN_URLS = env.list(
    "CONTEXT_BRAIN_URLS",
    default=["localhost:50051"],  # За замовчуванням один
)

# Або через окремі змінні
CONTEXT_BRAIN_SHARED = env("CONTEXT_BRAIN_SHARED", default="localhost:50051")
CONTEXT_BRAIN_NSZU = env("CONTEXT_BRAIN_NSZU", default=None)  # Опціонально

# Формуємо конфіг
BRAIN_CONFIGS = {}
if CONTEXT_BRAIN_SHARED:
    BRAIN_CONFIGS["shared"] = CONTEXT_BRAIN_SHARED
if CONTEXT_BRAIN_NSZU:
    BRAIN_CONFIGS["nszu"] = CONTEXT_BRAIN_NSZU
```

### Крок 3: Оновити views для підтримки вибору Brain

```python
# src/dashboard/views/index.py
def index(request):
    brain_instance = request.GET.get("brain", "all")  # "all", "shared", "nszu"
    
    if brain_instance == "all":
        # Агрегуємо з усіх Brain
        client = MultiBrainClient(settings.BRAIN_CONFIGS, redis_url)
        executions = await client.get_all_episodic_events(...)
    else:
        # Використовуємо конкретний Brain
        endpoint = settings.BRAIN_CONFIGS[brain_instance]
        client = BrainDataClient(endpoint, redis_url)
        executions = await client.get_episodic_events(...)
```

---

## Висновок

1. **ContextShield** - використовується в NSZU, потрібна інтеграція в інші проекти
2. **ContextZero** - поки що в планах
3. **ContextView** - потрібна підтримка множинних Brain для моніторингу різних проектів
