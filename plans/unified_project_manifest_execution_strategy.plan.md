---
name: Unified Project Manifest Execution Strategy
overview: Поетапна оцінка складності, аналіз ризиків та стратегія тестування (Execution Strategy) для впровадження Unified Project Manifest. Доповнює основний архітектурний план unified_project_manifest_66253c21.plan.md.
todos:
  - id: execute-phase-1
    content: "Фаза 1: Імплементація ContextUnityProject core schema та rejection-тестування"
    status: done
  - id: execute-phase-2
    content: "Фаза 2: Імплементація Migration Overlay model та валідації board-станів"
    status: done
  - id: execute-phase-3
    content: "Фаза 3: Імплементація проекційного шару генерації артефактів (Registration, Configs)"
    status: pending
  - id: execute-phase-4
    content: "Фаза 4: Уніфікація Router extensions (compiled artifacts vs overrides)"
    status: pending
  - id: execute-phase-5
    content: "Фаза 5: Пілотна міграція nszu (remote-router) та traverse (commerce-overlay)"
    status: pending
  - id: execute-phase-6
    content: "Фаза 6: Міграція pinkpony та tagrai, після чого оновлення Workshop UX"
    status: pending
isProject: false
---

# Unified Project Manifest Execution Strategy

Цей план фокусується виключно на процесі імплементації, оцінці складності (T-Shirt Size), управлінні ризиками та **стратегії тестування** для переходу на нову архітектуру підключення проєктів.
Він тісно пов'язаний і доповнює основний архітектурний маніфест: [unified_project_manifest_66253c21.plan.md](file:///home/oleksii/Projects/contextunity/plans/unified_project_manifest_66253c21.plan.md).

## Фундаментальні правила виконання

1. **Test-Driven Schema Design:** Перед написанням логіки сервісів мають бути написані `rejection tests`, які "завалюють" невалідні маніфести.
2. **Double-Run Safety:** У фазі перемикання сервісів (Фаза 4) генерування нових бандлів має відбуватись паралельно зі старим механізмом реєстрації. Розрив старого механізму робиться лише після зеленого пайплайну на NSZU (Фаза 5).
3. **Strict Sequencing:** Фаза 6 (PinkPony та Tagrai) **НЕ МОЖЕ** починатись до повного закриття Фази 5 і досягнення parirty по ContextWorker (зокрема gRPC schedules).

---

## Поетапний план та стратегія тестування

### Phase 1: Implement `ContextUnityProject` core schema
*Мета: Закодувати валідатор та парсер єдиного маніфесту (v1alpha Target Schema).*

- **Складність:** M (Medium)
- **Ризики:** 
  - Бажання допустити "деталі реалізації окремого проекту" у валідатор базової платформи.
  - Уникнення суворості (strictness) енумів та ідентифікаторів.
- **Стратегія тестування:**
  - **Rejection Tests (Negative):** Написати тест-кейси для провалу парсингу, якщо:
    - Відсутні необхідні поля (`project.id`, `router.graph`, `services` presence map).
    - Використовуються unqualified імена моделей (напр., `gpt-5` замість `openai/gpt-5-mini`).
    - У `router.policy` одночасно передано і `ai_model_policy_ref`, і inline `ai_model_policy`.
    - Невірно вказано `worker.mode` (наприклад, `trigger-only` без визначення `workflows`).
    - Присутні legacy-маркери чи міграційні поля замість стабільних атрибутів.
  - **Validation Tests (Positive):** 4 reference маніфести з [головного плану](file:///home/oleksii/Projects/contextunity/plans/unified_project_manifest_66253c21.plan.md) (формату target) повинні парситись без попереджень.

### Phase 2: Implement `Migration Overlay` model
*Мета: Створити окрему модель для міграції існуючих проєктів з підтримкою тимчасових legacy-полів.*

- **Складність:** S (Small)
- **Ризики:** Витік тимчасових міграційних полів та прапорців (`embedded_router_runtime`, `direct_temporal_bypass`) до стабільної схеми Phase 1.
- **Стратегія тестування:**
  - **Schema Isolation Tests:** Довести кодом, що будь-який об'єкт типу `ContextUnityMigrationOverlay` не взаємодіє зі стабільною схемою безпосередньо.
  - **Reference Coupling Test:** Overlay не може бути звалідованим, якщо поле `target_ref` вказує на неіснуючий файл `contextunity.project.yaml`.
  - **Matrix Coverage Test:** Кожен boolean-флаг у `legacy_bridges` повинен обов'язково мати відповідний айтем у списку `gaps` (coverage > 0).

### Phase 3: Implement projection layer for generated artifacts
*Мета: Створити генератори (компілятори), що транслюють YAML маніфест у JSON/Python рантайм-бандли (Router Registration, BiDi Executor Bootstraps, Worker Task Bindings).*

- **Складність:** L (Large)
- **Ризики:** Це найскладніший інфраструктурний шматок. Механізми генерації впливають на те, як Router/Commerce сприймають тули, графи та моделі.
- **Вузьке місце:** Доставка згенерованих артефактів (файлів) до відповідних сервісів у потрібний момент їхнього життєвого циклу.
- **Стратегія тестування:**
  - **Idempotency Tests:** Повторний запуск генератора на тому самому маніфесті (без змін) не повинен створювати жодних git diff-ів або хеш-розбіжностей у скомпільованих `.json` / `.yaml` артефактах.
  - **Snapshot Testing:** Вивід генераторів на 4-х еталонних манифестах фіксується (snapshots). Будь-яка майбутня зміна у логіці генератора має порівнюватись зі snapshot-артефактом.
  - **Missing Dependencies Test:** Якщо `Worker` секція `disabled`, генератор `.env.example` та `mise.tasks.toml` не повинен включати змінні та команди Temporal.

### Phase 4: Router extension unification (Dynamic Push)
*Мета: Переведення `ContextRouter` на прийом єдиного `ContextUnityProject` маніфесту через gRPC (Dynamic Push) замість старого `RegisterTools`.*

- **Складність:** L (Large)
- **Ризики:** Злам механізму розширення роутера або компрометація ідентичності (Tenant Hijacking) через підміну поля `tenant`.
- **Стратегія тестування:**
  - **Dynamic Push Acceptance Test:** Створити ендпоїнт `RegisterManifest`, що приймає повний JSON маніфесту. Перевірити, що валідація відпрацьовує і роутер інстанціює графи/тули коректно.
  - **Hash-Idempotency Test:** Якщо проект посилає той самий маніфест двічі (хеш співпадає з кешом Redis), Router повинен пропускати дорогу ре-ініціалізацію інструментів і одразу повертати "ok".
  - **Fallback Recovery Test:** Відновлення Router-а після рестарту має коректно підтягувати збережені маніфести з Redis.
  - **Tenant Isolation Security Test:** Довести, що Router відхиляє маніфест (PermissionError), якщо переданий `tenant` не збігається з дозволеними тенантами у `ContextToken` (Layer A), або якщо Redis `verify_project_owner` показує, що такий `project_id` вже закріплений за іншим тенантом (Layer C). Інструменти мають інстанціюватися з прив'язкою строго до перевіреного `tenant` маніфесту.

### Phase 5: Pilot migration: `nszu` then `traverse`
*Мета: Перевірка архітектури на живих проєктах (remote Router -> Commerce Overlay).*

- **Складність:** M (Medium) (по S/M на кожен проєкт)
- **Ризики:** Втрата працездатності BiDi стріму (NSZU) або шляхів синхронізації/Harvester-а (Traverse) через неправильний overlay-роутинг.
- **Стратегія тестування:**
  - **NSZU E2E Test:** 
    - Тест: Виконання SQL-запиту з Chat UI має успішно відпрацювати через згенерований `BiDi stream bootstrap config` (а не через хардкод в `chat/apps.py`).
    - Verification Tool: У логах роутера має бути зафіксований `executor_id: nszu-sql`.
  - **Traverse Integration Test:** 
    - Тест: Команда синхронізації `connectors/sync_products.py` має отримати доступ до Commerce overlays не через `PROJECT_DIR` / path hacking, а використовуючи generated overlay bundle.
    - Переконатись, що Harvester здатний знайти taxonomy overlays.

### Phase 6: Pilot migration: `pinkpony` then `tagrai`, then refresh `Workshop`
*Мета: Усунення важкого архітектурного боргу (embedded constraints, direct SDK usages) та підняття UI.*

- **Складність:** XL (Extra Large)
- **Ризики:** 
  - Для *PinkPony*: 8+ direct internal imports з `contextrouter` та *відсутність ContextWorker parity* для Temporal. Це блокер для цього етапу.
  - Для *Tagrai*: 25+ direct router imports, де host app інжектить конфіги в Router internals.
- **Стратегія тестування:**
  - **PinkPony Boundary Enforcement Test:** Запуск локального лінтера/grep-тесту, який гарантує відсутність `from contextrouter.modules.*` та `from temporalio` в усій кодовій базі PinkPony. 
  - **PinkPony Worker Parity Test:** До того, як відмовитись від `temporalio`, створюється Test Schedule Report у ContextWorker. gRPC виклики `StartWorkflow` та `GetTaskStatus` мають показувати ту саму поведінку і resilient orchestration, що і direct client.
  - **Tagrai Service Integration Test:** Переконатись, що app завантажується як remote service-integrated application без прокидання env overrides (таких як model configs) всередину роутера (все йтиме через `generated registration bundle`).
  - **Workshop UI Test:** Acceptance-тести на фронтенд-модулі Workshop — можливість імпорту `contextunity.project.yaml` і візуалізації його стану (visual builder).

---

## Важливі залежності (Critical Dependencies)

- **ContextWorker Parity** (Блокує Фазу 6 - *PinkPony*): Перш ніж PinkPony мігрує, `ContextWorker` gRPC API повинен підтримувати створення розкладів (schedules), retry-політики та керування воркерами, які PinkPony зараз виконує напряму через `temporalio`.
- **Commerce BiDi Tools Definition** (Блокує Фазу 3): Платформа Commerce повинна бути повністю проаналізована та описана у формати `group: commerce-matcher`, щоб генератор вмів прокидати 15+ існуючих тулів як `federated / router-local`.

## Completion Log (ContextUnity Target Schema & Execution Logic)

- **Phase 1**: Completed. `ContextUnityProject` Pydantic models with exhaustive negative rejection tests have been integrated into `services/contextcore`.
- **Phase 2**: Completed. `ContextUnityMigrationOverlay` model with dependency coverage checks (legacy bridges vs gaps vs blocking) integrated into `services/contextcore`.
- **Phase 3**: Completed. Initial `ArtifactGenerator` implemented in `services/contextrouter/manifest/generators.py`. Successfully transforms `nszu` test payload into Router Registration, BiDi Bootstrap, and Worker Bindings.
- **Phase 4**: Completed. Dynamic Push Architecture implemented via `RegisterManifest` gRPC RPC. Added Manifest Idempotency (Hash Deduplication in Redis) and strict 3-Layer Tenant Isolation (Token Tenant Matching, Granular Scopes, Redis Ownership Verification).
