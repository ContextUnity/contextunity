---
id: platform-cli-local-topology-summary
title: "contextunity як центр керування, цілі та режими light/full: стислий виклад"
doc_type: plan
status: planned
services:
  - core
  - cli
  - brain
  - router
  - worker
  - shield
  - forge
---

# contextunity як центр керування, цілі та режими light/full: стислий виклад

Це виклад проєкту рішення
[ADR-0024](../adr/0024-single-platform-command-targets-and-run-modes.md) і
двох майлстоунів:
[P-103](../specs/platform/P-103-contextunity-control-centre-service-commands-and-targets.md) та
[P-104](../specs/platform/P-104-service-owned-local-start-run-modes-and-launch-lock.md).
Статус: чернетка, чекає на ваше рішення. Нічого з цього ще не реалізовано.

## Ідея

Кожен сервіс зберігає власну команду керування. Команда `contextunity` — це
центр керування всіма сервісами, і вона є лише в пакеті `contextunity-cli`. Де
живе кожен сервіс, описує іменована **ціль** у конфігурації. На чому сервіс
працює, визначає одне налаштування `run_mode`: `light` або `full`. Нових
механізмів безпеки немає: доступ ноутбука до продакшену визначає звичайний
токен.

## Ключові рішення

**1. Команди сервісів лишаються назавжди; `contextunity` показує їх усі.**

```bash
pip install contextunity-brain          # VPS лише з Brain, без CLI
contextbrain serve                      # керування сервісом його власною командою

pip install contextunity-cli            # додає команду contextunity
contextunity brain serve                # те саме, що contextbrain serve
contextunity local up                   # власні можливості центру керування
contextunity status
contextunity tui                        # потрібне доповнення: pip install "contextunity-cli[tui]"

pip install "contextunity-cli[local]"   # CLI і всі п'ять сервісів: повний стек
```

`contextbrain`, `contextrouter`, `contextworker`, `contextshield`,
`contextunity-forge`, `contextunity-core` не змінюються й не зникають. Команди
сервісу описані один раз, у самому сервісі: і `contextbrain`, і
`contextunity brain` виконують той самий код. `contextunity-cli` залежить лише
від Core, а сервіси показує ті, що встановлені.

**2. Ціль описує, де кожен сервіс.**

```yaml
# ~/.contextunity/contextunity.yml
targets:
  staging:
    router: {place: local}                              # запустить local up
    worker: {place: local}
    brain:  {place: remote, endpoint: "brain.example.net:443"}
    shield: {place: remote, endpoint: "shield.example.net:443"}
    forge:  {place: absent}                             # у цій схемі його немає
```

`local` — сервіс запускає `contextunity local up` на цій машині. `remote` —
сервіс уже десь працює; токен дає `contextunity auth login`. `absent` — сервісу
немає. Ціль `local` вбудована: усе встановлене запускається локально.

Усі команди `contextunity`, `status` і TUI читають ту саму ціль. Для токенів
використовуються наявні механізми (`auth login`, профілі в `credentials.json`
та перевірки прив'язки адреси й профілю з `P-102`, які вже закрили знахідки
аудиту `K4` і `K10`). Нового формату зберігання токенів під кожен сервіс чи
ціль не створюється. Замість окремих `--url` і ручного розведення адрес є
`--target` (за потреби з `--profile`).

**3. Два режими запуску: `light` і `full`.**

```yaml
# brain.yml
run_mode: light    # SQLite, без зовнішньої інфраструктури
# run_mode: full   # PostgreSQL
```

| Сервіс | `light` | `full` |
|---|---|---|
| Brain | SQLite | PostgreSQL |
| Worker | Huey | Temporal |
| Router | файлове сховище на хості | Redis |
| Shield | SQLite | PostgreSQL |

Обидва режими постійні. SQLite і Huey лишаються назавжди. `light` — це також
справжня мала інсталяція на одному VPS, а не лише режим для ноутбука.

Кожна можливість сервісу працює в обох режимах з однаковими результатами й
помилками. Якщо функція є в одному режимі, а в іншому відсутня чи імітується —
це дефект. Для кожного сервісу один набір тестів виконується проти обох
режимів. Дозволені лише записані експлуатаційні межі `light`: один хост, одна
копія сервісу, без масштабування й без відмовостійкості. `run_mode` ніколи не
впливає на права доступу.

**4. Кожен сервіс запускає себе сам.** `contextunity local up` запускає сервіси
окремими процесами їхніми власними командами запуску, чекає на готовність і
зупиняє у зворотному порядку. Запуск сервісів усередині CLI зникає.

**5. `local up` вимкнено, доки його не ввімкнув `local init`.**

```yaml
local_up: allowed     # записує contextunity local init
local_up: forbidden   # записують шаблони Ansible і Compose на серверах
```

Без запису — заборонено. Це захищає від випадкового запуску другої копії
сервісу поруч зі справжньою на продакшен-хості. На `contextbrain serve` і на
`run_mode` це не впливає.

**6. Ноутбук і продакшен: тільки те, що вже є.** Сервіс на ноутбуці звертається
до сервісу на VPS зі звичайним токеном, який видав Shield. Що можна читати чи
писати і для яких тенантів — те, що записано в токені. Продакшен із Shield уже
відкидає токени, створені на ноутбуці. Адрес і паролів Redis, Temporal та бази
на ноутбуці немає, тому реєстр сервісів, розклади й міграції недосяжні.

## Що зміниться в щоденних командах

Як сьогодні, усе локально:

```bash
contextunity local init
contextunity local up
contextunity local up --only brain,router     # лише частина сервісів
```

Локальний Router проти Brain на VPS:

```bash
contextunity target add staging --router local --worker local \
    --brain remote=brain.example.net:443 --shield remote=shield.example.net:443 --forge absent
contextunity auth login --target staging      # токен від Shield на VPS
contextunity local up --target staging        # запустить Router і Worker
contextunity status --target staging          # де кожен сервіс, режим, стан
contextunity tui --target staging
contextunity memory search "запит" --target staging
contextunity target use staging               # зробити ціль типовою
```

Мала інсталяція на одному VPS у режимі `light`, без CLI:

```bash
pip install contextunity-brain contextunity-router
# у brain.yml і router.yml: run_mode: light
contextbrain serve
contextrouter serve
```

Керування сервісом на його хості — як і раніше:

```bash
contextshield project-create acme
contextworker serve
```

Перенесення даних із локального Brain у віддалений: через наявний API Brain з
токеном, який має право запису в потрібний тенант. Окрема зручна команда —
можливе пізніше доповнення (запис у беклозі `BKL-BRAIN-010`), у цей проєкт
вона не входить.

Що перестане працювати: `--url remote:...` у `contextunity`,
`local up` на сервері з розгорнутою конфігурацією. Команди сервісів і файли
розгортання, які їх викликають, не змінюються.

## Що винесено за межі цього проєкту

- **Ліміт запитів на токен.** Токен лише на читання все одно може надіслати
  дуже багато запитів. Це окремий майлстоун
  [P-005](../specs/platform/P-005-per-token-request-limit.md).
- **Продакшен без Shield.** Там кожен, хто має `CU_PLATFORM_SECRET`, може
  створити будь-який токен. Правило: на ноутбук копіюється токен, ніколи не
  секрет. Повноцінне рішення чекає на окремий механізм авторизації; прогалину
  записано в беклозі
  ([BKL-CORE-015](../specs/backlog/core/scoped-operator-tokens-without-shield.md)).

## Питання, які потребують вашого рішення

Відкритих питань не лишилося. Вирішено: команди сервісів лишаються назавжди;
`contextunity` є лише в `contextunity-cli` і залежить тільки від Core; TUI —
окреме доповнення; назви `light` і `full`; SQLite і Huey лишаються; окремого
механізму «гостьових» токенів і окремого майлстоуну перенесення пам'яті немає.
