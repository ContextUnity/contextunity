# ContextCommerce Admin Copilot Interface

## Overview

Цей план описує інтерактивний інтерфейс у Django Admin (Wagtail/Oscar) з чатом+інструментами, який напряму формує allowlisted патчі в БД і викликає LLM через ContextRouter (detect_intent + tool routing), а також фоновий граф агентів для періодичного контролю якості даних.

## Goals

- Створити інтерактивний адміністративний інтерфейс для керування каталогом
- Інтегрувати ContextRouter для агенних операцій
- Реалізувати allowlisted патчі для безпечних змін
- Запускати фонові агенти для контролю якості
- Підтримувати аудитованість всіх змін

## UI/UX в Django Admin: "chat + mutable diff form"

### Сторінка редагування товару

Layout:
- **Ліва панель (≈ 1/3): Chat + Runs**
  - чат (історія повідомлень)
  - кнопки: `Suggest patch`, `Explain`, `Verify`, `Apply`, `Revert`, `Queue for review`
  - статус run-а (streamed via SSE)
- **Права панель (≈ 2/3): Mutable interface**
  - "Current DB" (read-only snapshot)
  - "Proposed patch" (editable)
  - "Diff" (field-by-field)
  - "Sources/Provenance" (що стало підставою для зміни)

Ключова ідея:
- LLM **ніколи** не "пише напряму". Він генерує *пропозицію патчу*.
- Патч застосовується або автоматично (high confidence + permission), або через UI approve.

## Backend інтеграція з ContextRouter

### Endpoint-и (мінімально потрібні)

- `POST /admin-copilot/chat` - обробка повідомлень користувача
- `GET /admin-copilot/runs/<run_id>/events` (SSE) - проксі SSE подій від ContextRouter
- `GET /admin-copilot/products/<product_id>/snapshot` - повертає allowlisted snapshot з БД
- `POST /admin-copilot/products/<product_id>/apply-patch` - застосовує allowlisted patch з аудитом

## Security: Direct DB write з granular permission model

Використовуємо вже обрану granular permission model:

- `CATALOG_PATCH_TYPE` - змінює `product.name` як `product_type`
- `CATALOG_PATCH_DISPLAY` - змінює `product.extra_attrs.display_name`
- `CATALOG_PATCH_ENRICHMENT` - змінює `category_id`, `model_id`, `color_id`, `variant`, `extra_attrs.sex`

Додаткові для сайту/Horoshop:
- `HOROSHOP_READ`
- `HOROSHOP_WRITE_STATUS`
- `HOROSHOP_WRITE_CONTENT`
- `HOROSHOP_WRITE_SEO`

Базові вимоги:
- multi-tenant scoping
- Bisquit provenance на кожному кроці
- audit row: хто/коли/який патч/яка впевненість/які джерела

## UI Technology Stack

**Вибір: HTMX + Alpine** (щоб лишатися близько до AG-UI/A2UI)

Практичні бібліотеки:
- `htmx` (core)
- `htmx-ext-sse` - підписка на SSE та заміна фрагментів HTML по івентах
- `htmx-ext-ws` (опційно) - для WebSocket при необхідності
- `alpinejs` - локальний стан (draft patch, toggles, drawers, optimistic UI)

## Memory levels

1. **Run-state (ephemeral)** - всередині LangGraph state під час одного run-а
2. **Session memory (short-lived)** - історія чату в межах редагування товару
3. **Tenant memory (long-lived)** - політики/гайдлайни стилю бренду, tone-of-voice, SEO rules
4. **Product memory (long-lived)** - verified facts per product з provenance

## Definition of Done

- [ ] Django Admin интерфейс з чатом+формою патчів
- [ ] SSE endpoint для streaming подій від ContextRouter
- [ ] Allowlist полів для безпечних змін
- [ ] Audit trail для кожної операції
- [ ] HTMX+Alpine UI для інтерактивності