# GAP-4: Worker — виклики Brain/Router без токена

**Статус:** ✅ ЗАКРИТО (раніше зафіксовано як GAP, фактично вже реалізовано)  
**Пріоритет:** High  
**Сервіс:** ContextWorker  

## Проблема (як було зафіксовано)

GAP фіксував що Worker не передає ContextToken при зверненнях до Brain, тому Brain не може верифікувати що запит приходить від авторизованого сервісу.

## Поточний стан — ЗАКРИТО

Аудит виявив що токен вже **реалізований і передається**:

### `contextworker/core/brain_token.py` (існує)

```python
@lru_cache(maxsize=1)
def get_brain_service_token() -> ContextToken:
    return ContextToken(
        token_id="worker-brain-service",
        permissions=(
            Permissions.BRAIN_READ,
            Permissions.BRAIN_WRITE,
            Permissions.MEMORY_READ,
            Permissions.MEMORY_WRITE,
            Permissions.TRACE_WRITE,
        ),
    )
```

### `contextworker/jobs/retention.py` (передає токен)

```python
from contextworker.core.brain_token import get_brain_service_token

brain = BrainClient(host=brain_endpoint, mode="grpc", token=get_brain_service_token())
```

## Залишкова проблема — brain_integration.py

`contextworker/subagents/brain_integration.py` використовує внутрішній хак:

```python
# ⚠️ Внутрішній API — крихко!
metadata = self.brain_client._get_metadata()
await self.brain_client._stub.AddEpisode(req, metadata=metadata)
```

Це обходить публічний API `BrainClient` і використовує приватний `_stub` і `_get_metadata()`.

### Правильний підхід

Замість прямого виклику `_stub.AddEpisode` треба використовувати публічний метод `client.memory.add_episode(...)`.

**TODO:** Рефакторинг `BrainIntegration.record_subagent_step` → використати `BrainClient.memory.add_episode()` 
Зараз не критично (token передається через `_get_metadata()`), але код крихкий.

## Що ще перевірити (Open Items)

- [ ] Рефакторити `brain_integration.py:105-111` на публічний `client.memory.add_episode()` API
- [ ] Переконатись що Worker → Router також передає токен якщо/коли це буде потрібно
- [ ] Аудит: перевірити всі місця де Worker створює `BrainClient` чи всі вони передають токен

## Знайдені місця з токеном

| Файл | Передає токен? |
|------|----------------|
| `jobs/retention.py` | ✅ `get_brain_service_token()` |
| `subagents/brain_integration.py` | ⚠️ Через `_get_metadata()` хак |
| `service.py` | Перевірити |
