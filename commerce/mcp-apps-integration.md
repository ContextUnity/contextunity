# MCP Apps Implementation for ContextCommerce

## Overview

Цей план описує, як додати MCP Apps (tool+UI, auto-render, two-way comms) у майбутній ContextCommerce Admin Copilot, не ламаючи поточний підхід REST+SSE та allowlisted DB writes.

## Scope / де це "сидить"

- MCP Apps потрібні для **інтерактивних міні-інтерфейсів** в середині чату/адмінки (наприклад: review черги патчів, ручний матчинг продуктів, bulk approve/deny, taxonomy mapping UI).
- У Traverse зараз нема Django UI; тому "імплементація" тут = **архітектурний контракт** + план інтерфейсу між:
  - ContextCommerce (UI + auth + allowlisted DB writes)
  - ContextRouter (agent graph + tool routing + AG-UI events)
  - MCP App Server (tools + UI surfaces)

## Мінімальний target дизайн (3 компоненти)

### 1) MCP App Server (tools + UI)

Окремий сервіс (або підмодуль ContextCommerce), який:
- експонує MCP tools
- деякі tools мають **UI descriptor** ("tool+UI")
- віддає HTML (або статичний bundle) для iFrame
- приймає виклики з iFrame назад у tools (two-way)

### 2) ContextCommerce Admin UI (renderer)

- отримує run events по SSE (як і зараз у плані)
- якщо в подіях з'являється MCP App UI block → **рендерить iFrame** в чаті

### 3) ContextRouter (orchestrator)

- при виконанні агентів/інтентів викликає tools
- стрімить tool events (AG-UI)
- у tool result може прийти `ui` (MCP App) → UI має з'явитися автоматично

## Контракт "tool+UI" (AG-UI-compatible)

### Tool definition (концептуально)

- `tool.name`: наприклад `product_match_review`
- `tool.args_schema`: JSON schema
- `tool.ui` (optional):
  - `kind`: `iframe`
  - `url`: absolute URL до app endpoint
  - `title`: заголовок
  - `height`: px/auto
  - `capabilities`: список дозволених дій у цій app (наприклад `approve_match`, `reject_match`)

### Tool call events (SSE)

ContextRouter → ContextCommerce SSE stream має містити події:
- `tool_call_start` (name, args, call_id)
- `tool_call_result` (call_id, result)
  - якщо `result.ui` присутній → UI layer рендерить iFrame

## Two-way communication (iFrame → tools)

Рекомендований MVP контракт:
- iFrame app **не ходить напряму в БД**.
- iFrame app викликає **тільки allowlisted endpoints** MCP App Server:
  - `POST /mcp/tools/<tool_name>/call`
  - `GET /mcp/apps/<app_id>` (HTML)
  - `GET /mcp/apps/<app_id>/state` (optional)
- App Server у свою чергу:
  - або викликає ContextCommerce allowlisted write endpoints
  - або пише у власні таблиці "draft/approval" (якщо потрібно)

## Auth / Security

### Токени

ContextCommerce видає короткоживучий `mcp_app_token` (JWT/opaque) з:
- `tenant_id`, `user_id`
- `run_id`, `tool_call_id`
- `scopes` (allowlist)
- TTL 5–15 хв
iFrame отримує токен через:
- query param + одноразовий exchange
- або `postMessage` handshake після завантаження iFrame

### Allowlist

allowlist на рівні:
- які tools доступні
- які DB поля дозволено змінювати (узгоджено з існуючим `apply-patch` allowlist)
- які домени дозволені для `frame-src`

### CSP / iframe

- ContextCommerce встановлює CSP:
  - `frame-src` тільки на trusted MCP App Server origin
  - `connect-src` для SSE/HTTP потрібних origin
- App Server встановлює:
  - `frame-ancestors` тільки ContextCommerce origin

## MVP: перший MCP App

Щоб "помацати" повний цикл tool+UI+two-way без e-commerce транзакцій:

- **App 1: Product match review**
  - рендерить список unmatched `site_catalog.product` + кандидати
  - actions: `approve_match(site_product_id, product_id)` / `reject_match(...)`
  - writes: тільки `site_catalog.product_match` (status, match_method='manual')

Альтернатива (якщо хочеш швидше для адмінки):

- **App 1b: Patch proposal approval queue**
  - список proposals з можливістю approve/deny

## Milestones

1. **Architecture decision**: де хостимо MCP App Server (всередині ContextCommerce чи окремо)
2. **Events contract**: мінімальний набір AG-UI подій + `ui` payload schema
3. **Security**: токени + CSP + allowlist
4. **MVP App**: один "tool+UI" з two-way викликами
5. **Observability**: audit trail + event log для кожного tool_call/app_action

## Open Questions

1. MCP App Server: окремий сервіс чи Django app всередині ContextCommerce?
2. Чи прив'язуємося до CopilotKit/AG-UI reference implementation, чи робимо мінімальний сумісний формат (HTMX/Alpine renderer)?
3. Який перший MCP App: `Product match review` чи `Patch approval queue`?

## Definition of Done

- [ ] MCP App Server з tool definitions
- [ ] "tool+UI" contract реалізований
- [ ] Two-way communication (iFrame → tools)
- [ ] Security model (tokens, CSP, allowlist)
- [ ] MVP App (product match review або patch approval queue)
- [ ] SSE streaming для tool events
- [ ] Audit trail для всіх operations