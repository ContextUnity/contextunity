# Критичні Пріоритети (Вищі за Phase 3)

## 🔴 Option A: Brain gRPC Integration - КРИТИЧНО!

### Чому це критично?

**Проблема**: Зараз Router (особливо Gardener) використовує **прямий доступ до БД** (`psycopg`), що **обходить всю систему безпеки**.

```
❌ ПОТОЧНИЙ СТАН (НЕБЕЗПЕЧНО):
Router/Gardener
  └─> psycopg (direct DB access)
      └─> Postgres
          └─> ❌ Немає перевірки ContextToken
          └─> ❌ Немає tenant isolation
          └─> ❌ Немає audit trail
```

```
✅ ПРАВИЛЬНИЙ СТАН (БЕЗПЕЧНО):
Router/Gardener
  └─> BrainClient (gRPC)
      └─> Brain gRPC Service
          └─> ✅ ContextToken validation
          └─> ✅ Tenant isolation (RLS)
          └─> ✅ Audit trail
          └─> Postgres
```

### Що не працює зараз:

1. **ContextToken не валідується** - будь-хто може читати дані
2. **Tenant isolation порушується** - можна читати дані інших tenant'ів
3. **Немає audit trail** - не можна відстежити хто що робив
4. **Security model не працює** - вся система прав обходиться

### Що потрібно зробити:

1. **Завершити Brain gRPC Service** (proto вже є, потрібна реалізація)
2. **Замінити direct DB в Gardener** на BrainClient
3. **Додати ContextToken forwarding** в gRPC metadata
4. **Валідація токенів** в Brain gRPC handlers

### Файли для змін:

- `contextbrain/src/contextbrain/service/brain_service.py` - реалізувати gRPC handlers
- `contextrouter/src/contextrouter/modules/providers/storage/postgres.py` - замінити на BrainClient
- `contextrouter/src/contextrouter/cortex/graphs/commerce/gardener/agentic_graph.py` - використовувати BrainClient

### Час: ~1-2 дні

---

## 🎯 Option B: Matcher Agent - Високий Пріоритет

### Чому це важливо?

**Matcher Agent** - це ключовий агент для product matching в Commerce. Без нього:
- Неможливо автоматично зіставляти товари
- Потрібно ручна робота
- Немає автоматизації matching процесу

### Що потрібно зробити:

1. **Створити Matcher Graph** в Router
2. **Vector search** для пошуку схожих товарів
3. **Rule matching** для точного зіставлення
4. **Інтеграція з Commerce** для збереження результатів

### Файли для створення:

- `contextrouter/src/contextrouter/cortex/graphs/commerce/matcher/graph.py`
- `contextrouter/src/contextrouter/cortex/graphs/commerce/matcher/tools.py`
- Інтеграція з Commerce gRPC

### Час: ~1-2 дні

---

## Порівняння Пріоритетів

| Задача | Пріоритет | Час | Критичність | Блокує |
|--------|-----------|-----|-------------|--------|
| **Brain gRPC** | 🔴 КРИТИЧНО | 1-2 дні | Безпека | Security model |
| **Matcher Agent** | 🟡 Високий | 1-2 дні | Функціональність | Product matching |
| **Phase 3.1 Visualization** | 🟢 Середній | 4-6 год | UX | Нічого |
| **Phase 3.2 Tool Discovery** | 🟢 Середній | 4-6 год | Покращення | Нічого |

---

## Рекомендація

### Якщо безпека критична → **Brain gRPC Integration**

**Чому:**
- ✅ Вирішує критичну проблему безпеки
- ✅ Розблоковує ContextToken security model
- ✅ Потрібно для production
- ✅ Блокує інші security features

**Коли робити:** Зараз, перед production deployment

---

### Якщо потрібна функціональність → **Matcher Agent**

**Чому:**
- ✅ Ключова функціональність для Commerce
- ✅ Автоматизує важливий процес
- ✅ Покращує продуктивність

**Коли робити:** Якщо потрібен автоматичний matching

---

### Якщо все ок → **Phase 3 (Visualization + Tool Discovery)**

**Чому:**
- ✅ Покращує developer experience
- ✅ Не критично для роботи системи
- ✅ Nice-to-have features

**Коли робити:** Коли основні функції готові

---

## Висновок

**Якщо система йде в production** → **Brain gRPC Integration** має найвищий пріоритет!

**Якщо потрібна функціональність** → **Matcher Agent** має високий пріоритет.

**Якщо все стабільно** → **Phase 3** можна робити для покращення UX.

---

**Питання:** Що важливіше зараз - безпека чи функціональність?
