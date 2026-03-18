---
name: Unified Project Manifest
overview: Створити один canonical master-plan для уніфікації підключення зовнішніх проектів до ContextUnity через прозорий project-to-platform contract, стабільний runtime boundary у `contextcore`/`contextrouter`, оновлену роль `Workshop` як future Integration Studio та послідовну міграцію `nszu`, `traverse`, `pinkpony`, `tagrai`.
todos:
  - id: verify-runtime-boundary
    content: "Зафіксувати canonical runtime boundary: `contextcore` contracts + `contextrouter` registration/stream execution + tenant/project ownership"
    status: done
  - id: catalog-integration-patterns
    content: Зафіксувати 4 наявні стилі інтеграції (`nszu`, `traverse`, `pinkpony`, `tagrai`) як вхідні archetypes для canonical project contract
    status: done
  - id: define-project-schema
    content: Спроєктувати `ContextUnityProject` schema та projection model для Router/Commerce/Worker/env/tasks без дублювання runtime semantics
    status: done
  - id: formalize-bidi-execution
    content: Зафіксувати BiDi federated execution як first-class project execution boundary через Router graphs
    status: done
  - id: router-extension-unification
    content: Уніфікувати conceptual model для `RegisterTools`, plugin manifests, dev overrides та embedded Router usage навколо одного runtime contract
    status: done
  - id: reframe-workshop-role
    content: Переформулювати `ContextWorkshop` як optional declarative/compiler layer і майбутній Integration Studio поверх canonical project contract
    status: done
  - id: move-second-wave-drift
    content: Перенести або пере-класифікувати наступну хвилю drifting plans (`high_runtime_dispatcher_and_sandboxes`, `service-mesh-plan`) і проставити dependency notes в суміжних планах
    status: done
  - id: service-boundary-remediation
    content: Скласти backlog архітектурних змін у `contextcore`, `contextrouter`, `contextcommerce` для усунення tenant/path/startup antipatterns
    status: done
  - id: publish-updated-integration-model
    content: Оновити master-plan і docs так, щоб onboarding нового проєкту пояснювався через один прозорий контракт без project-specific bootstrap
    status: done
    notes: "docs/projects.md updated to describe manifest-driven onboarding flow. NSZU migrated to ProjectBootstrapConfig.from_env() as reference. Post-migration cleanup note updated."
  - id: target-schema-spec
    content: Оформити окрему `v1alpha Target Schema spec` з allowed sections, enums, validation rules і semantic constraints
    status: done
  - id: migration-overlay-spec
    content: Оформити окремий `Migration Overlay` format для existing projects без змішування з stable ContextUnity contract
    status: done
  - id: project-overlay-mapping
    content: Прогнати `nszu`, `traverse`, `pinkpony`, `tagrai` через `Target Schema + Migration Overlay` і зафіксувати exact gaps
    status: done
    notes: "NSZU: fully manifest-driven (March 2026). CU_TENANT_ID eliminated globally — replaced with contextcore.sdk.identity.get_tenant_id() sourced from manifest project.tenant. ProjectBootstrapConfig.from_env() bootstrap, 11 legacy settings removed. Traverse: commerce-overlay archetype, path coupling + env-driven gaps identified (4 gaps). PinkPony: embedded-router with 8 direct contextrouter imports + direct Temporal bypass (4 gaps). Tagrai: deep-embedded-router with 25+ internal imports (4 gaps). All overlays documented in plan."
  - id: bidi-spec
    content: Винести `BiDi federated execution` в окремий mini-spec як first-class execution boundary для project-owned tools
    status: done
  - id: worker-adoption-spec
    content: Зафіксувати `Worker adoption model` як maturity ladder (`disabled`, `trigger-only`, `durable-orchestrator`) з contract semantics
    status: done
  - id: workshop-refresh
    content: Переосмислити `Workshop` тільки після стабілізації schema, migration overlay, BiDi spec і Worker model
    status: pending
  - id: project-migration-sequence
    content: Розписати послідовну міграцію `nszu` -> `traverse` -> `pinkpony` -> `tagrai` з причинами такого порядку
    status: done
  - id: code-verified-current-state
    content: Зафіксувати code-verified поточний стан кожного проекту (зокрема pinkpony direct Temporal, traverse zero Worker, tagrai 25+ deep imports)
    status: done
  - id: graph-template-registry
    content: Зафіксувати graph template registry model (hardcoded templates в registration.py) і відобразити в schema
    status: done
  - id: brain-embedding-contract
    content: Розширити brain секцію schema — embedding model (Brain-level), KG capabilities, retention policy
    status: done
  - id: shield-zero-contracts
    content: Додати shield/zero contract blocks (secret resolution, PII pipeline) замість тільки enabled/disabled
    status: done
  - id: schema-versioning
    content: Визначити schema evolution strategy (v1alpha → v1beta → v1) з backward compatibility rules
    status: done
  - id: commerce-bidi-tool-model
    content: Зафіксувати Commerce як BiDi tool provider (15 tools) окремо від overlay model
    status: done
  - id: health-readiness-testing
    content: Додати operational contracts — health probes, readiness checks, manifest validation, testing mode
    status: done
  - id: pilot-nszu-traverse
    content: "Пілотна міграція nszu (remote-router) та traverse (commerce-overlay)"
    status: done
    notes: "NSZU: manifest complete (contextunity.project.yaml in cu-projects/nszu). Traverse: manifest + migration overlay created (feature/contextunity-manifest branch). Schema validated. Gaps: path coupling (PROJECT_DIR), mise startup, env identity, direct queue import. 4-phase migration path documented."
  - id: pilot-pinkpony-tagrai
    content: "Міграція pinkpony та tagrai, після чого оновлення Workshop UX"
    status: done
    notes: "PinkPony: manifest (news_engine template, 4 LLM nodes) + migration overlay created (feature/contextunity-manifest branch). Gaps: 8 direct router imports, direct Temporal bypass, env identity. 4-phase migration path. Tagrai: manifest (rag_retrieval template, 4 Vertex AI nodes) + migration overlay created. Gaps: 25+ deep router imports, config mutation, manual identity. 4-phase migration path. All schemas validated."
isProject: false
---

# Unified ContextUnity Project Integration Plan

**Related Plans:**
- [Security: Per-Project Signing & Token Isolation](file:///home/oleksii/Projects/contextunity/plans/security_asymmetric_isolation.plan.md)
- [Authorization: Unified AccessManager & Permissions](file:///home/oleksii/Projects/contextunity/plans/access_authorization_unification.plan.md)


## Goal

Сформувати один canonical master-plan для підключення проектів до ContextUnity так, щоб:

- новий проект підключався через один зрозумілий project-to-platform contract;
- runtime boundary платформи залишався стабільним і прозорим;
- `Router`, `Commerce`, `Worker`, `Brain`, `Shield` споживали стабільні declarative артефакти, а не handwritten bootstrap-код;
- `Workshop` будувався поверх цього контракту як окремий сервіс, а не як центр runtime-архітектури;
- існуючі проекти мігрували послідовно, без одночасного переписування всього стеку.

## Canonical Direction

Поточний план є єдиним canonical master-plan для цієї ініціативи.

Він об'єднує:

- аналіз реальних integration archetypes;
- незалежну архітектурну перевірку runtime boundary;
- schema/projection model для `contextunity.project.yaml`;
- backlog усунення platform-project leakage;
- оновлену роль `ContextWorkshop` як future Integration Studio;
- migration sequence для `nszu`, `traverse`, `pinkpony`, `tagrai`.

## Independent Verification Outcome

Незалежна перевірка показує, що найстабільніший контракт у реальному коді вже існує не в `workshop`, а в runtime-рівні:

- [services/contextcore/src/contextcore/discovery.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/discovery.py)
- [services/contextrouter/src/contextrouter/service/payloads.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/service/payloads.py)
- [services/contextrouter/src/contextrouter/service/tool_factory.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/service/tool_factory.py)
- [docs/projects.md](/home/oleksii/Projects/contextunity/docs/projects.md)
- [/home/oleksii/Projects/cu-projects/nszu/src/chat/apps.py](/home/oleksii/Projects/cu-projects/nszu/src/chat/apps.py)

Цей runtime-контракт уже задає правильну межу:

- `ContextUnity` надає shared services, security, discovery, orchestration, graph templates, tool shells.
- Проєкт володіє власними prompts, локальними executor-ами, секретами, схемами БД, бізнес-логікою та доменними адаптерами.
- Платформа не повинна імпортувати project code напряму і не повинна вимагати окремого onboarding-механізму для кожного нового проєкту.

## What The Codebase Shows Today

Зараз існують щонайменше 4 різні патерни інтеграції:

- `nszu` як remote Router project з `RegisterTools` + BiDi SQL stream: [src/chat/apps.py](/home/oleksii/Projects/cu-projects/nszu/src/chat/apps.py), [src/chat/router_client.py](/home/oleksii/Projects/cu-projects/nszu/src/chat/router_client.py)
- `traverse` як project overlay поверх `ContextCommerce`, розмазаний між `.env`, `mise`, project paths і startup registration: [.mise.toml](/home/oleksii/Projects/cu-projects/traverse/.mise.toml), [README.md](/home/oleksii/Projects/cu-projects/traverse/README.md), [services/contextcommerce/src/pim/apps.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/pim/apps.py)
- `pinkpony` як thin client, що імпортує Router graph напряму in-process, хоча декларує сервісну інтеграцію: [src/pinkpony/core/router.py](/home/oleksii/Projects/cu-projects/pinkpony/src/pinkpony/core/router.py), [src/pinkpony/config.py](/home/oleksii/Projects/cu-projects/pinkpony/src/pinkpony/config.py)
- `tagrai` як transport layer, що вбудовує `contextrouter` package і прокидує йому env/TOML overrides: [apps/api/src/main.py](/home/oleksii/Projects/cu-projects/tagrai/apps/api/src/main.py), [apps/api/src/core/app_settings.py](/home/oleksii/Projects/cu-projects/tagrai/apps/api/src/core/app_settings.py), [AGENTS.md](/home/oleksii/Projects/cu-projects/tagrai/AGENTS.md)

Це суперечить задекларованій моделі project/service separation у [docs/projects.md](/home/oleksii/Projects/contextunity/docs/projects.md), де проекти мають інтегруватися через `contextcore` SDK і gRPC.

## Root Technical Antipatterns To Resolve First

1. Startup side effects instead of an integration control plane.

Проблема: `ContextCommerce` реєструє tools, відкриває BiDi stream і синхронізує ключі в Shield прямо з `AppConfig.ready()`: [services/contextcommerce/src/pim/apps.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/pim/apps.py)
Наслідок: інтеграційний контракт захований у boot sequence, а не описаний явно.

1. Fragmented tenant identity.

Проблема: tenant одночасно живе в токенах, payload, env, graph state і hardcoded fallbacks типу `traverse`/`default`: [services/contextrouter/src/contextrouter/cortex/graphs/commerce/enricher/nodes.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/cortex/graphs/commerce/enricher/nodes.py), [services/contextcommerce/src/pim/apps.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/pim/apps.py), [services/contextcore/contextcore-fulldoc.md](/home/oleksii/Projects/contextunity/services/contextcore/contextcore-fulldoc.md)
Наслідок: новий проект не має одного очевидного джерела істини для tenant isolation.

1. Multiple incompatible extension mechanisms.

Проблема: паралельно існують `RegisterTools`, manifest plugins, `override_path`, direct package embedding: [plans/unity/_in_progress/high_plugin_architecture.md](/home/oleksii/Projects/contextunity/plans/unity/_in_progress/high_plugin_architecture.md), [services/contextrouter/src/contextrouter/core/plugins.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/core/plugins.py), [services/contextrouter/src/contextrouter/cli/app.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/cli/app.py)
Наслідок: немає єдиної production-grade історії розширення ядра під проект.

1. Path/env coupling instead of typed contracts.

Проблема: `HARVESTER_CONFIG_DIR`, `PROJECT_DIR`, `HARVESTER_MODULES`, `CONTEXTCOMMERCE_SYNC_PRODUCTS_PATH` є частиною інтеграційного API: [services/contextcommerce/.env.example](/home/oleksii/Projects/contextunity/services/contextcommerce/.env.example), [services/contextcommerce/src/harvester/registry.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/harvester/registry.py), [services/contextcommerce/src/pim/views/products/attributes.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/pim/views/products/attributes.py)
Наслідок: платформа знає файлову структуру конкретного проекту, а проект знає внутрішню структуру платформи.

1. Service boundary leakage.

Проблема: частина проектів імпортує `contextrouter` напряму, минаючи сервісні контракти: [src/pinkpony/core/router.py](/home/oleksii/Projects/cu-projects/pinkpony/src/pinkpony/core/router.py), [apps/api/src/main.py](/home/oleksii/Projects/cu-projects/tagrai/apps/api/src/main.py)
Наслідок: важко розвивати Router як справжній shared runtime, бо він одночасно і пакет, і сервіс, і host-specific kernel.

## Target Architecture

Потрібно поєднати два рівні в одну узгоджену модель:

- canonical runtime contract;
- canonical project connection contract.

### 1. Canonical runtime contract

Зафіксувати як основний runtime boundary:

- `ContextUnit` / `ContextToken` / gRPC contracts у `contextcore`;
- `RegisterTools` / graph template config / `ToolExecutorStream` у `contextrouter`;
- tenant/project ownership registry;
- SDK-based service access і discovery.

Це є справжня платформа.

### 2. Canonical project connection contract

`contextunity.project.yaml` має бути source of truth не для всіх internal mechanics, а саме для project-to-platform integration intent.

Він має стати source of truth для:

- project metadata: `name`, `tenant`, `profile`, `runtime`
- service bindings: які сервіси потрібні (`router`, `brain`, `worker`, `commerce`, `shield`, `zero`)
- router integration: graphs, tools, BiDi/remote mode, prompt assets, model policy, fallback policy, tracing policy
- commerce overlay: supplier configs, metadata/taxonomy assets, connector declarations, sync directions
- pipelines/workflows: schedule, worker queues, infra targets
- observability and secret references
- compatibility outputs: `.env.example`, `mise` tasks, generated plugin/registration bundles, projected harvester configs

### 3. BiDi federated execution is first-class

Особливо важливо зафіксувати: ключовий execution boundary для project-owned code проходить через `Router graph -> ToolExecutorStream -> project process`.

Це означає:

- `Router` вирішує що виконувати на рівні graph/tool orchestration;
- project виконує власний код, SQL, API calls або локальні adapters у своїй межі довіри;
- секрети, DSN, project-side credentials і domain execution logic не мають мігрувати в `ContextUnity` services;
- `BiDi federated execution` не є optional detail, а є однією з центральних причин, чому contract взагалі має бути platform/project split, а не pure embedding.

Для contract це означає окрему обов'язкову semantic area:

- які tools виконуються через Router locally/internally;
- які tools є federated і вимагають `ToolExecutorStream`;
- який project-side executor відповідає за кожен tool group;
- які graph templates покладаються на federated execution;
- які runtime prerequisites потрібні, щоб graph міг безпечно делегувати виконання назад у project.

### 4. Worker is capability-based, not mandatory

`Worker` не повинен штучно роздувати contract, якщо project його ще не використовує активно.

Тому в canonical contract секція `worker` має бути capability-based:

- `disabled`
  - project не використовує Worker взагалі;
- `trigger-only`
  - project використовує `StartWorkflow` / `GetTaskStatus` для durable background jobs;
- `durable-orchestrator`
  - project описує workflow bindings, schedules, task queues, retry/timeout policy;
- `future-sandbox`
  - reserved for later Worker-hosted code execution or compute isolation, only after runtime support is truly production-ready.

На поточний момент реальний код показує:

- `StartWorkflow` і `GetTaskStatus` вже є справжнім contract surface;
- `ExecuteCode` в `Worker` існує в proto/service, але ще не є зрілим production contract;
- отже manifest не повинен робити `ExecuteCode` центральним use case до його реального дороблення.

### 3. What the manifest must not do

- не дублювати internal runtime semantics `Router` і `ContextCore`;
- не ставати новим transport contract;
- не описувати project business logic у стилі generated platform code;
- не змушувати platform services імпортувати project Python modules напряму.

### Responsibility Split

- `ContextCore`
  - owns canonical public runtime contracts, versioning, permission semantics, tenant identity rules, discovery and registry primitives;
  - if needed, owns only the pure data model for project manifest, not compiler/deployment logic.
- `ContextWorkshop`
  - owns higher-level compiler/validator (env projections, operator tasks, interactive Studio)
  - acts as an optional authoring layer, not runtime authority.
  - **Note:** Initial `ArtifactGenerator` lives in **`contextcore.manifest.generators`** (not Workshop)
    because SDK-side compilation must run in the project process. Workshop adds additional projection
    generators (env templates, deploy artifacts, UI visualizations) after the core manifest contract stabilizes.
- `ContextRouter`
  - owns execution/runtime of graphs and tools; consumes generated Router artifacts only
- `ContextCommerce`
  - owns reusable commerce primitives; consumes generated commerce overlays instead of project paths
- project repos
  - own business truth, prompt/domain assets, supplier/store semantics, and secret references

### Cause-Effect Logic

```mermaid
flowchart TD
projectRepo[ProjectRepo]
projectManifest[ProjectManifest]
workshopCompiler[WorkshopCompiler]
coreContracts[ContextCoreContracts]
routerArtifacts[RouterArtifacts]
commerceArtifacts[CommerceArtifacts]
workerArtifacts[WorkerArtifacts]
projectExecutors[ProjectExecutors]
services[ContextUnityServices]

projectRepo --> projectManifest
projectRepo --> projectExecutors
projectManifest --> workshopCompiler
coreContracts --> services
workshopCompiler --> routerArtifacts
workshopCompiler --> commerceArtifacts
workshopCompiler --> workerArtifacts
routerArtifacts --> services
commerceArtifacts --> services
workerArtifacts --> services
services --> projectExecutors
```



Логіка така:

- platform runtime живе в `contextcore` + services;
- `contextunity.project.yaml` описує integration intent, але не заміняє runtime contracts;
- `workshop` компілює manifest у payloads/config/artifacts для вже існуючого platform contract;
- поки contract не canonical, будь-який новий файл стає ще одним джерелом правди;
- тому спочатку треба зафіксувати runtime boundary, schema і projection model;
- лише потім мігрувати сервіси на споживання generated artifacts;
- лише після цього мігрувати проекти по черзі.

## Canonical Project Contract Shape

Основний фокус зараз не на full pipeline factory, а на одному універсальному contract для підключення project repo до `ContextUnity`.

### Sections

- `project`
  - `id`, `name`, `tenant`, `profile`, `runtime_mode`
- `services`
  - які shared services споживає проект: `router`, `brain`, `worker`, `commerce`, `shield`, `zero`
- `router`
  - `graph_template` або allowed graph mode
  - `tools`
  - `tool_execution_mode` (`stream`, `embedded-dev`, `service-only`)
  - prompts/model policy/tracing bindings
  - federated execution bindings for project-side tools
- `brain`
  - tenant usage, knowledge domains, memory/search/upsert capabilities
- `commerce`
  - overlays, suppliers, sync connectors, metadata sources
- `worker`
  - mode: `disabled | trigger-only | durable-orchestrator | future-sandbox`
  - schedules, queues, workflow bindings
  - retry/timeout/durability policy
  - workflow ownership and execution boundary
- `integration`
  - generated registration bundle, env projections, operator tasks
- `secrets`
  - only references and ownership rules, never raw secret values

### Required outputs

Після нормалізації цей contract має projection-ами породжувати лише зрозумілі артефакти:

- `router registration bundle`
- `tool executor bootstrap config`
- `bidi federated execution bootstrap config`
- `commerce overlay bundle`
- `worker schedule/workflow bindings`
- `.env.example` / operator config fragments
- `mise` / CLI task projections
- docs-facing integration summary

### Validation test

Контракт вважається правильним, якщо:

- `nszu` можна описати без handwritten startup payload;
- `nszu` можна описати так, щоб BiDi execution залишав SQL/DB logic усередині project boundary;
- `traverse` можна описати без path hacks і project-root imports у `ContextCommerce`;
- `Worker` секція не вимагає вигадувати workflows для project, який їх поки реально не використовує;
- `pinkpony` і `tagrai` можна описати через target-state manifests плюс окремі migration overlays без легітимізації legacy manifest modes;
- onboarding нового project пояснюється через цей YAML без окремого “special recipe”.

### Draft `contextunity.project.yaml`

Нижче не фінальний стандарт, а робоча чернетка schema taxonomy, достатньо близька до того, що треба буде формалізувати в `ContextCore`/`Workshop`.

```yaml
apiVersion: contextunity/v1alpha1
kind: ContextUnityProject

project:
  id: nszu
  name: ContextMed Analytics
  tenant: nszu

services:
  router: { enabled: true }
  brain: { enabled: true }
  shield: { enabled: true }
  zero: { enabled: true }

router:
  graph:
    id: nszu
    mode: template
    template: sql_analytics
    nodes:
      - name: planner
        type: llm
        model: openai/gpt-5-mini
        model_secret_ref: CONTEXTROUTER_PLANNER_MODEL_KEY
        prompt_ref: "src/chat/prompts.py::PLANNER_PROMPT"
        pii_masking: true

      - name: tool_execution
        type: tool
        tool_binding: execute_medical_sql

      - name: verifier
        type: llm
        model: inception/mercury-2
        model_secret_ref: CONTEXTROUTER_VERIFIER_MODEL_KEY
        prompt_ref: "src/chat/prompts.py::VERIFIER_PROMPT"
        pii_masking: true

      - name: visualizer
        type: llm
        model: inception/mercury-2
        model_secret_ref: CONTEXTROUTER_VISUALIZER_MODEL_KEY
        prompt_ref: "src/chat/prompts.py::VISUALIZER_PROMPT"
        prompt_variants_ref: "src/chat/prompts.py::VISUALIZER_SUB_PROMPTS"
        pii_masking: true

    edges:
      - from: planner
        to: tool_execution
      - from: tool_execution
        to: verifier
      - from: verifier
        to: visualizer
        condition: success
      - from: verifier
        to: planner
        condition: retry
    config:
      max_retries: 2

  tools:
    - name: execute_medical_sql
      type: sql
      execution: federated
      executor_id: nszu-db-executor
      entrypoint: chat.stream_executor.start_executor_stream
      config:
        read_only: true
        max_rows: 500
        statement_timeout_ms: 5000
        schema_description_ref: "src/chat/prompts.py::DB_SCHEMA"

  policy:
    ai_model_policy:
      default_ai_model: openai/gpt-5-mini
      fallback_ai_models: [anthropic/claude-3-5-sonnet-20241022]
    tracing_enabled: true

secrets:
  - owner: project
    resolver: env
    keys: [DATABASE_URL, REDIS_URL]
  - owner: contextunity
    resolver: env
    keys: [LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY]
```

### Top-level sections

- `project`
  - identity: `id`, `name`, `tenant`
- `services`
  - which ContextUnity services the project consumes (toggle flags)
- `router`
  - graph: self-contained nodes (each carries `model`, `model_secret_ref`, `prompt_ref`, `pii_masking`)
  - tools: each tool is complete — federated tools include `executor_id` and `entrypoint` inline
  - policy: default/fallback models, tracing
- `secrets`
  - grouped by owner + resolver; `model_secret_ref` keys are NOT duplicated here (already declared on nodes)

### Early schema sketch status

The following early schema sketch was superseded by the formal `v1alpha Target Schema` below.

Important interpretation rule:

- only the `v1alpha Target Schema`, `Migration Overlay`, and mini-spec sections are normative;
- any earlier exploratory wording must not be interpreted as expanding stable manifest enums or allowing legacy manifest modes.

### `project` section

Minimal target-state fields:

- `id`
- `name`
- `tenant`

Target-state values are defined only in the formal `v1alpha Target Schema` section below.

### `router` section

This remains the most important section for onboarding, but normative allowed values are defined only in the formal `v1alpha Target Schema`.

Stable subsections:

- `graph`
  - `id`
  - `mode`
  - `template`
  - `nodes[]` — per-node configuration:
    - `name` — node identifier (e.g. `planner`, `verifier`)
    - `type` — `llm`, `tool`, or `router`
    - `model` — provider-qualified model key (for `llm` nodes)
    - `model_secret_ref` — env variable name holding the API key (for `llm` nodes)
    - `prompt_ref` — reference to the prompt source (format: `module::VARIABLE`)
    - `prompt_variants_ref` — reference to sub-prompts dict (for parallel visualization etc.)
    - `pii_masking` — whether to anonymize/deanonymize around this node's LLM call
    - `tool_binding` — which registered tool this node executes (for `tool` nodes)
    - `description` — human-readable purpose
  - `edges[]` — connections between nodes with optional conditions
  - `config` — flat key-value overrides (e.g. `max_retries`)
- `tools[]`
  - `name`, `type`, `execution`
  - `executor_id` + `entrypoint` — for federated tools (merged, no separate `federated_execution` section)
  - `config` (including `schema_description_ref` for lazy resolution)
- `policy`
  - ai model policy (default/fallback models), tracing toggle

### Formal Block: `Model Selection Policy`

Model selection is part of the project contract and must be normalized in the plan.

Each LLM node specifies its own `model` and `model_secret_ref`. The project's `.env` holds the corresponding API keys. At manifest compilation time, `ArtifactGenerator` (which lives in `contextcore.manifest.generators`, not Router) resolves `model_secret_ref` values from the **project's** `os.environ`. The SDK bootstrap then handles secret delivery based on Shield availability.

Required naming rule:

- all `model` identifiers must be provider-qualified canonical Router keys
- valid examples:
  - `openai/gpt-5-mini`
  - `vertex/gemini-2.5-flash`
  - `inception/mercury-2`

This is not optional style guidance. It matches Router runtime behavior:

- unqualified model names must not be treated as valid target schema values
- the target schema should use `model`, not raw provider-less aliases

Suggested shape for per-node model + prompt configuration:

```yaml
router:
  graph:
    nodes:
      - name: planner
        type: llm
        model: openai/gpt-5-mini
        model_secret_ref: CONTEXTROUTER_PLANNER_MODEL_KEY
        prompt_ref: "src/chat/prompts.py::PLANNER_PROMPT"
        pii_masking: true
  policy:
    ai_model_policy:
      default_ai_model: openai/gpt-5-mini
      fallback_ai_models:
        - anthropic/claude-3-5-sonnet-20241022
```

Field set for `AiModelPolicy`:

- `default_ai_model`
- `fallback_ai_models`

Meaning:

- `default_ai_model`
  - fallback model for nodes that don't specify their own `model`
- `fallback_ai_models`
  - ordered retry chain when the primary model fails

Normalization rule:

- `node_overrides` and `ai_model_secret_refs` are permanently removed.
- `role_bindings` are permanently removed — replaced by per-node `model` declarations.
- `prompts_ref` on `policy` is deprecated — prompts belong on each LLM node via `prompt_ref`.
- PII masking is configured per-node, not as a global `zero.pii_pipeline` toggle.

### `ai_model` vs secret naming

Target schema terminology should be:

- `model`
  - canonical provider-qualified Router model identifier (e.g., `openai/gpt-5-mini`)
- `model_secret_ref`
  - env variable name that holds the API key for this model (e.g., `CONTEXTROUTER_PLANNER_MODEL_KEY`)

Avoid using `_key` in the `model` field itself, because `_key` is too easily confused with API key naming.

### How API keys flow

1. Project's `.env` contains the API keys (sourced from `gopass`, GitHub Secrets, or similar).
2. At bootstrap, `ArtifactGenerator` (in `contextcore.manifest.generators`) resolves each node's `model_secret_ref` from the project's `os.environ`, mapping provider → secret value.
3. SDK bootstrap extracts resolved secrets from the bundle.
4. **Shield available (production):** SDK calls `PutSecret` to Shield directly: `{tenant}/api_keys/{provider}` = value. Bundle sent to Router WITHOUT secrets.
5. **Shield unavailable (dev/staging):** SDK includes secrets inline in the bundle. Router stores them per-tenant in memory (`_project_secrets`). At LLM call time, `create_llm(tenant_id=...)` falls back to `_project_secrets` when Shield lookup fails.
6. **Single-tenant (Router owns keys):** Router uses its own env (`config.openai.api_key`). `model_secret_ref` not needed.
7. The manifest YAML stores only references (`model_secret_ref`), never raw API key values.

> **Future change:** When Shield proxy for LLM API keys is fully operational,
> `model_secret_ref` resolution may shift from `os.environ` to Shield `PutSecret` /
> `GetSecret` calls exclusively. The manifest field stays the same — only the
> SDK resolution backend changes. See [Security Plan](file:///home/oleksii/Projects/contextunity/plans/security_asymmetric_isolation.plan.md) AD-10.

Key architectural principle: `ArtifactGenerator` runs **project-side** (in the project's process via `contextcore` SDK), not Router-side. This ensures:
- Secrets are resolved from the correct `os.environ` (project's, not Router's)
- Project can send secrets directly to Shield without Router as intermediary
- Router receives ready-to-apply bundles — no manifest compilation needed

### `router.tools` — federated execution

Federated execution is declared **inline on each tool**, not in a separate section.

When a tool has `execution: federated`, it must also specify:

- `executor_id` — identifier for stream multiplexing
- `entrypoint` — Python callable or class path in the project

Example:

```yaml
tools:
  - name: "execute_medical_sql"
    type: "sql"
    execution: "federated"
    executor_id: "nszu-db-executor"
    entrypoint: "chat.tools.MedicalSQLTool"
    config:
      read_only: true
      max_rows: 500
```

Rules:

- if `execution: federated`, then `executor_id` is required (validated by model)
- secret-bearing tools should default to `federated`, not `router-local`
- DSN and credentials stay in the project process — Router sends requests via BiDi stream

### SDK Bootstrap (`contextcore.sdk.bootstrap`)

`register_and_start()` is the canonical project integration point.
One call handles manifest compilation, Router registration, secret sync,
and BiDi stream executor:

```python
from contextcore.sdk.bootstrap import register_and_start

register_and_start(
    manifest_path="contextunity.project.yaml",
    router_url=settings.CONTEXTROUTER_URL,
    project_id=settings.CU_PROJECT_ID,
    prompt_map={
        "src/chat/prompts.py::PLANNER_PROMPT": PLANNER_PROMPT,
    },
    tool_handler=my_tool_handler,
)
```

Internally this performs: manifest validation → bundle compilation →
secret sync (Shield or inline) → `RegisterManifest` gRPC → BiDi
stream executor in background daemon thread → reconnection with
exponential backoff. All transparent to the project.

> **Antipattern: `AppConfig.ready()` side effects.** `register_and_start()`
> must be called **explicitly** — in a management command, explicit startup
> hook, or dedicated entrypoint — not hidden inside Django's `AppConfig.ready()`.
> Hiding control plane in `ready()` means Django won't start if Router is
> unavailable, and makes it impossible to restart the app without re-registering.

### Federated Tool Execution (`tool_handler` pattern)

The SDK is **pure transport** — it does NOT contain tool implementations.
Projects provide a `tool_handler` callback to `register_and_start()`:

```python
# In your project's apps.py or startup code:
from contextcore.sdk import FederatedToolCallContext


def my_tool_handler(tool_name: str, args: dict, auth_context: FederatedToolCallContext) -> dict:
    """Handle tool execution requests from Router."""
    if tool_name == "execute_medical_sql":
        assert auth_context.caller_tenant
        return tools.execute_safe_query(args["sql"])
    raise ValueError(f"Unknown tool: {tool_name}")

register_and_start(
    ...,
    tool_handler=my_tool_handler,
)
```

The project owns all tool execution logic:
- SQL validation (SELECT/WITH only, forbidden patterns)
- Database connection (Django `connection`, psycopg, etc.)
- Result formatting and limits
- Domain-specific guards

Note: `FederatedTool` and `FederatedSQLTool` classes have been removed from the SDK.
The `tool_handler` callback pattern is simpler and keeps tool logic in the project.

### `worker` section

This section must scale from “unused” to “durable orchestration” without forcing fake complexity.

Minimal shape:

```yaml
worker:
  mode: trigger-only
  workflows:
    - workflow_type: harvest
      task_queue: harvester-tasks
      trigger: manual
  schedules: []
```

Proposed `mode` values:

- `disabled`
- `trigger-only`
- `durable-orchestrator`
- `future-sandbox`

Field semantics:

- `disabled`
  - no Worker coupling in the project contract
- `trigger-only`
  - project can call `StartWorkflow` / `GetTaskStatus`
- `durable-orchestrator`
  - project declares queues, workflows, schedules, retry/timeout rules
- `future-sandbox`
  - reserved for later `ExecuteCode`-style mature usage; not canonical yet

Suggested fields:

- `mode`
- `workflows[]`
  - `workflow_type`
  - `task_queue`
  - `input_contract_ref`
  - `ownership`
- `schedules[]`
  - `id`
  - `workflow_type`
  - `cron`
  - `timezone`
- `execution_policy`
  - `retries`
  - `timeouts`
  - `idempotency`

### `commerce` section

Only present for projects like `traverse`.

Suggested fields:

- `overlay_mode`
- `suppliers_ref`
- `connectors[]`
- `taxonomy_ref`
- `sync_flows[]`
- `admin_extensions`

Important rule:

- `commerce` must describe overlays and adapters, not raw project root paths or import hacks

### `integration` section

This section bridges manifest intent to generated artifacts.

Suggested fields:

- `registration.mode`
- `registration.output`
- `env.output`
- `tasks.output`
- `docs.output`
- `compatibility`
  - `legacy_bootstrap`
  - `manual_steps_required`

### Archetype mapping

This block should be read as a target-state summary.

Important rule:

- target-state archetypes belong to the stable manifest;
- current embedded/host integration shapes for existing projects belong only to migration overlays.

#### `nszu`

- `archetype: remote-router`
- `router.tools[*].execution = federated`
- `router.policy.ai_model_policy.role_bindings` covers planner/verifier/visualizer
- `worker.mode = disabled`
- `commerce` absent

#### `traverse`

- `archetype: commerce-overlay`
- `router` present for matcher/gardener flows
- `router.policy.ai_model_policy.role_bindings` covers matcher/gardener/enrichment/wiki
- `commerce` heavy
- `worker.mode = trigger-only` or `durable-orchestrator` depending on adopted background jobs

#### `pinkpony`

- target `archetype: remote-router`
- target `runtime_mode: service-integrated`
- migration overlay captures the current embedded-router legacy state
- target state removes direct in-process Router coupling from the production contract

#### `tagrai`

- target `archetype: remote-router`
- target `runtime_mode: service-integrated`
- migration overlay captures the current transport-host legacy state
- explicit rewrite target toward canonical service-integrated contract

### Schema design rules

- all secrets are references, never values
- runtime semantics must be referenced, not duplicated
- every optional service section must be omittable
- every generated artifact must be derivable from one manifest
- legacy modes must be explicit and time-bounded, not hidden defaults
- all `ai_model` values must be provider-qualified Router identifiers
- model identifiers and API key references must use different names and semantics

## Target Schema vs Migration Overlay

Щоб не змішувати постійний platform contract з тимчасовим migration context, модель треба розділити на два рівні.

### 1. Target Schema

Це те, що має бути зафіксовано в `ContextUnity` як canonical contract.

Воно описує:

- як new project підключається до platform;
- які service sections підтримуються officially;
- які fields є нормальними для production;
- які generated artifacts є canonical outputs.

У target schema не повинно бути project-specific historical debt.

### 2. Migration Overlay

Це те, що потрібне лише для переходу існуючих проектів із `as-is` до `target-state`.

Воно описує:

- legacy integration shape;
- compatibility flags;
- manual migration steps;
- тимчасові bridge modes.

Migration overlay не є частиною довгострокового `ContextUnity` runtime contract.
Його місце:

- у цьому master-plan;
- у migration docs для конкретних projects;
- у майбутньому, можливо, у `Workshop migration mode`, але не в canonical production schema.

### Consequence for schema design

Отже:

- `ContextUnity` фіксує `Target Schema`;
- migration metadata існує окремо як `Migration Overlay`;
- legacy values не повинні ставати нормальними enum-значеннями в стабільній schema версії.

## Normative Target-State Contract

Усе нижче до секції `Migration Overlay` є normative target-state contract для stable `ContextUnity` integration model.

## `v1alpha Target Schema` Spec

Цей розділ є першим компактним stable schema artifact для `ContextUnity`.
Його призначення: дати одну узгоджену форму `contextunity.project.yaml`, яку можна буде далі формалізувати в коді, валідаторах і генераторах.

### Purpose

`v1alpha Target Schema` описує:

- як project підключається до `ContextUnity`;
- які service sections офіційно підтримуються;
- стратегію версіонування (`v1alpha` допускає breaking changes, `v1beta` - тільки additive, `v1` - stable contract);
- як задаються graph/tools/federated execution/model policy;
- як описується `Worker` без штучного ускладнення;
- які generated artifacts є canonical outputs.

### Non-goals

Ця schema не описує:

- migration-only historical debt;
- raw secret values;
- internal Router runtime implementation details;
- project business logic implementation;
- project-local filesystem paths як частину platform API.

### Top-level object

```yaml
apiVersion: contextunity/v1alpha1
kind: ContextUnityProject

project: {}
services: {}
router: {}
brain: {}
shield: {}
zero: {}
worker: {}
commerce: {}
observability: {}
integration: {}
secrets: {}
```

### Required top-level fields

- `apiVersion`
- `kind`
- `project`
- `services`
- `integration`
- `secrets`

### Allowed top-level sections

- `project`
- `services`
- `router`
- `brain`
- `shield`
- `zero`
- `worker`
- `commerce`
- `observability`
- `integration`
- `secrets`

### `project`

Required:

- `id`
- `name`
- `tenant`
- `archetype`
- `runtime_mode`

Optional:

- `ownership`

Allowed values:

- `archetype`
  - `remote-router`
  - `commerce-overlay`
- `runtime_mode`
  - `service-integrated`

Notes:

- legacy archetypes and bridge modes are intentionally excluded from stable `v1alpha` target schema;
- they belong to `Migration Overlay`, not to the production contract.

### `services`

Required:

- presence map for:
  - `router`
  - `brain`
  - `worker`
  - `commerce`
  - `shield`
  - `zero`

Per-service minimal shape:

```yaml
services:
  router: { enabled: true }
  brain: { enabled: true }
  worker: { enabled: false }
  commerce: { enabled: false }
  shield: { enabled: true }
  zero: { enabled: false }
```

### `router`

Required when `services.router.enabled = true`:

- `graph`
- `tools`
- `policy`

#### `router.graph`

Required:

- `id`
- `mode`

Allowed values:

- `mode`
  - `template`

Optional:

- `template` (must match an allowed registry value, e.g., `sql_analytics`, `gardener`, `dispatcher`, `rag_retrieval`, `news_engine`, `tagrai_assistant`)
- `config_ref`

Rule:

- `legacy-embedded` is not part of stable `v1alpha`; it belongs to `Migration Overlay`.

#### `router.tools[]`

Per-item required:

- `name`
- `type`
- `execution`

Optional:

- `description`
- `config_ref`
- `group` (e.g. `commerce-matcher` for bulk tool definitions)
- `source` (e.g. `commerce`)
- `authz`
  - `scope`
  - `tenant_binding`
  - `risk`
  - `permission_override`

Allowed values:

- `execution`
  - `federated`
  - `router-local`
  - `worker-trigger`

Rule:

- Commerce BiDi tools (like `fetch_vendor_data`, `bulk_link_products`) must be explicitly declared as federated or router-local tool groups in the manifest, rather than implicitly loaded.
- Standard tool permissions should be derived from tool identity and execution semantics; the stable manifest should not require redundant `permission: tool:<tool_name>` noise unless an explicit non-standard override is needed.
- Detailed authorization modeling for tools is defined in the [Authorization Plan](file:///home/oleksii/Projects/contextunity/plans/access_authorization_unification.plan.md).

#### `router.federated_execution`

Required when any tool uses `execution: federated`.

Required:

- `enabled`
- `stream.required`
- `stream.bootstrap`
- `executors[]`

Per-executor required:

- `executor_id`
- `tool_names`
- `runtime`
- `location`
- `entrypoint`

Rules:

- each federated tool must map to exactly one executor;
- `executor.location` must be `project`;
- federated execution is the canonical execution boundary for project-owned code invoked through Router graphs.

#### `router.policy`

Required:

- `allowed_tools`
- `ai_model_policy_ref` or inline `ai_model_policy`
- `prompts_ref`

Optional:

- `tracing_enabled`

Rule:

- `ai_model_policy_ref` and inline `ai_model_policy` are mutually exclusive.

### `Model Selection Policy`

Allowed shape:

```yaml
router:
  policy:
    ai_model_policy:
      default_ai_model: openai/gpt-5-mini
      fallback_ai_models:
        - openai/gpt-5-mini
        - vertex/gemini-2.5-flash
      role_bindings:
        planner: openai/gpt-5-mini
        verifier: openai/gpt-5-mini
        matcher: inception/mercury-2
      node_overrides: {}
      ai_model_secret_refs:
        openai: tenant/api_keys/openai
```

Required:

- `default_ai_model`

Optional:

- `fallback_ai_models`
- `role_bindings`
- `node_overrides`
- `ai_model_secret_refs`

Rules:

- all `ai_model` identifiers must be provider-qualified Router identifiers;
- examples:
  - `openai/gpt-5-mini`
  - `vertex/gemini-2.5-flash`
  - `inception/mercury-2`
- provider-less names are invalid in stable schema;
- `role_bindings` is the preferred normalized surface for per-task/per-role model selection;
- `node_overrides` is an advanced escape hatch only.

### `brain`

Required when `services.brain.enabled = true`:

- `tenant_scope`
- `capabilities`

Optional:

- `knowledge_domains`
- `embedding.model` (default: `all-MiniLM-L6-v2`)
- `storage_policy.retention_days`

### `shield`

Required when `services.shield.enabled = true`:

- `secret_resolution`
- `compliance_mode` (e.g., `standard`, `strict`)

**Session Token Model (see [Security Plan](file:///home/oleksii/Projects/contextunity/plans/security_asymmetric_isolation.plan.md)):**
When Shield is enabled, the project receives **session tokens** from Shield at startup.
Shield remains the authoritative signer and policy enforcer in Shield mode.
The manifest may still declare authorization intent and generated authz bundles,
but runtime permissions must be intersected with Shield policy rather than override it.
The project caches only the signed token string (no private keys in memory).

Security signing env vars (`CU_PROJECT_SECRET` or `CONTEXTSHIELD_GRPC_URL`)
are NOT part of the manifest — they live in `.env` exclusively.
Security is **always enforced** — no toggle, no `SECURITY_ENFORCEMENT` env var.
See security plan for full HMAC / Ed25519 session token flow.

### `zero`

Required when `services.zero.enabled = true`:

- `pii_pipeline`
- `anonymization_ref`

### `worker`

Required when `services.worker.enabled = true`:

- `mode`

Allowed values:

- `disabled`
- `trigger-only`
- `durable-orchestrator`

#### `worker.mode = disabled`

- no additional Worker fields required

#### `worker.mode = trigger-only`

Required:

- `workflows[]`

Per-workflow required:

- `workflow_type`
- `task_queue`
- `trigger`

#### `worker.mode = durable-orchestrator`

Required:

- `workflows[]`
- `execution_policy`

Optional:

- `schedules[]`

Per-workflow required:

- `workflow_type`
- `task_queue`
- `ownership`

Per-schedule required:

- `id`
- `workflow_type`
- `cron`
- `timezone`

Rule:

- `future-sandbox` is not part of stable `v1alpha`; it stays roadmap-only until Worker code execution becomes a real production contract.

### `commerce`

Required when `services.commerce.enabled = true`:

- `overlay_mode`

Optional:

- `suppliers_ref`
- `connectors`
- `taxonomy_ref`
- `sync_flows`
- `admin_extensions`

Rule:

- `commerce` describes overlays and adapters, not raw project-root paths or platform-side imports into project code.

### `observability`

Required:

- `health_probe`
- `readiness_check_mode` (e.g., `stream`, `poll`)

Optional:

- `expected_tools`

### `integration`

Required:

- `registration`
- `env`

Optional:

- `tasks`
- `docs`
- `testing` (`mock_mode`, `validation_command`)

Required nested fields:

- `registration.mode`
- `registration.output`
- `env.output`

### `secrets`

Required:

- `refs`

Per-ref required:

- `name`
- `owner`
- `resolver`

Rules:

- raw secret values are forbidden;
- env/deploy secret stores are acceptable as bootstrap transport;
- runtime resolution should happen through `Shield` or another declared resolver;
- model credentials should be described through refs, not inline values.

### Core validation rules

- every manifest must be derivable into canonical generated artifacts;
- every optional service section must be omittable;
- runtime semantics must be referenced, not duplicated;
- tenant identity must remain explicit and never rely on hidden defaults;
- no platform-side project import hooks may appear in schema values;
- no stable schema enum may encode legacy migration states.

### Canonical outputs

`v1alpha Target Schema` must support generation of:

- `router registration bundle`
- `bidi federated execution bootstrap config`
- `commerce overlay bundle`
- `worker schedule/workflow bindings`
- `.env.example` / operator config fragments
- `mise` / CLI task projections
- docs-facing integration summary

## Migration-Only Contract

Усе нижче до секції `BiDi Federated Execution` описує тільки migration semantics для existing projects і не розширює stable manifest contract.

## `Migration Overlay` Spec

`Migration Overlay` is a separate artifact that describes how an existing project moves from current integration reality to the stable `v1alpha Target Schema`.

It exists to prevent legacy coupling from leaking into the stable platform contract.

### Purpose

`Migration Overlay` describes:

- current integration style and technical debt;
- exact deltas between `as_is` and `target_state`;
- temporary bridge mechanisms allowed only during migration;
- sequencing, blockers, and generated migration tasks.

### Non-goals

`Migration Overlay` must not:

- redefine runtime semantics already covered by target schema;
- become the default onboarding contract for new projects;
- introduce new stable enums into `ContextUnity`;
- store business logic or secret values.

### Relation to target schema

Rules:

- every overlay must reference exactly one target manifest;
- a project may have an overlay only while migrating;
- a new project should start from `Target Schema` directly and need no overlay;
- when migration is complete, overlay should be deletable without changing the stable manifest.

### Artifact shape

```yaml
apiVersion: contextunity/v1alpha1
kind: ContextUnityMigrationOverlay

target_ref: contextunity.project.yaml

project:
  id: nszu

as_is:
  integration_style: startup-registration
  runtime_mode: service-integrated
  graph_embedding: external-template
  tool_execution: bidi-federated

# ✅ MIGRATED (March 2026)
# All legacy bridges resolved:
#   - startup_registration → SDK bootstrap (register_and_start + ProjectBootstrapConfig.from_env())
#   - env_model_overrides → manifest nodes (model, model_secret_ref, prompt_ref)
#   - direct_project_bootstrap → manifest-driven (project.id from manifest, not settings)
#   - CU_TENANT_ID eliminated globally → get_tenant_id() from SDK identity singleton
#   - CONTEXTROUTER_URL → CONTEXTROUTER_GRPC_URL (canonical)
# This overlay can now be deleted — NSZU is fully manifest-driven.

legacy_bridges: {}

gaps: []

migration_path:
  phases:
    - id: phase-1
      goal: replace startup registration with generated registration bundle
      changes:
        - migrate to ProjectBootstrapConfig.from_env()
        - remove 11 legacy model/fallback settings from settings.py
        - fix project_id bug in bootstrap.py (dict vs string)
      done_when:
        - no startup-time Router registration remains
        - all ai_model settings come from manifest

acceptance:
  done_when:
    - no startup-time Router registration remains
    - all ai_model settings come from generated policy artifacts
```

### Required top-level fields

- `apiVersion`
- `kind`
- `target_ref`
- `project`
- `as_is`
- `gaps`
- `migration_path`
- `acceptance`

### Allowed top-level sections

- `target_ref`
- `project`
- `as_is`
- `legacy_bridges`
- `gaps`
- `migration_path`
- `acceptance`
- `notes`

### `project`

Required:

- `id`

Optional:

- `name`
- `owner`

Rule:

- `project.id` must match the target manifest project id.

### `as_is`

Required:

- `integration_style`
- `runtime_mode`

Optional:

- `graph_embedding`
- `tool_execution`
- `worker_usage`
- `commerce_usage`
- `secret_bootstrap`
- `model_config_style`

Allowed values:

- `integration_style`
  - `startup-registration`
  - `embedded-router`
  - `service-import`
  - `commerce-overlay`
- `runtime_mode`
  - `service-integrated`
  - `embedded-legacy`
  - `migration-bridge`
- `graph_embedding`
  - `external-template`
  - `embedded-graph-module`
  - `package-import`
- `tool_execution`
  - `bidi-federated`
  - `router-local`
  - `mixed`
- `worker_usage`
  - `unused`
  - `trigger-only`
  - `partial-orchestrator`
- `secret_bootstrap`
  - `env-only`
  - `env-to-shield`
  - `mixed`
- `model_config_style`
  - `env-per-role`
  - `env-per-node`
  - `inline-code`
  - `mixed`

### `legacy_bridges`

Optional booleans that explicitly document temporary migration allowances.

Examples:

- `startup_registration`
- `env_model_overrides`
- `project_local_import_hacks`
- `embedded_router_runtime`
- `manual_secret_sync`
- `filesystem_path_injection`

Rules:

- every `true` legacy bridge must map to at least one gap item;
- no legacy bridge may appear in the stable target schema.

### `gaps[]`

Per-item required:

- `id`
- `title`
- `severity`
- `owner`
- `current_state`
- `target_state`

Optional:

- `blocking`
- `depends_on`
- `evidence`

Allowed values:

- `severity`
  - `high`
  - `medium`
  - `low`
- `owner`
  - `project`
  - `contextunity`
  - `shared`

Rule:

- gap statements should be cause-and-effect oriented, not generic refactor wishes.

### `migration_path`

Required:

- `phases`

Per-phase required:

- `id`
- `goal`
- `changes`
- `done_when`

Optional:

- `depends_on`
- `risks`

Rule:

- phases should be ordered so that contract-stabilizing work happens before project rewrites that depend on it.

### `acceptance`

Required:

- `done_when`

Optional:

- `verification`
- `rollback_notes`

Rule:

- acceptance must be testable and observable from code/config/runtime behavior.

### Overlay validation rules

- overlay fields may describe legacy states, but may not redefine stable service contracts;
- every legacy enum value must live only in the overlay, never in target schema;
- every overlay gap should map either to platform remediation, project remediation, or both;
- overlays should be project-specific and disposable;
- overlay completion should monotonically reduce `legacy_bridges`.

### Project archetype mapping

#### `nszu`

- `as_is.integration_style: startup-registration`
- `as_is.tool_execution: bidi-federated`
- `as_is.model_config_style: env-per-node`
- primary gaps:
  - startup registration in Django app startup
  - env-based node model overrides need normalization into `ai_model_policy`

#### `traverse`

- `as_is.integration_style: commerce-overlay`
- `as_is.tool_execution: mixed`
- `as_is.worker_usage: trigger-only`
- `as_is.model_config_style: env-per-role`
- primary gaps:
  - commerce overlays and sync flows need stable manifest projections
  - model/task settings need normalization into one Router policy surface

#### `pinkpony`

- `as_is.integration_style: service-import`
- `as_is.graph_embedding: package-import`
- primary gaps:
  - direct imports from `contextrouter` internals violate service boundary
  - project must move to remote Router contract and generated registration artifacts

#### `tagrai`

- `as_is.integration_style: embedded-router`
- `as_is.runtime_mode: embedded-legacy`
- `as_is.graph_embedding: embedded-graph-module`
- primary gaps:
  - rewrite onto the general remote contract is required
  - embedded Router runtime must not survive into target-state architecture

### Canonical overlay outputs

`Migration Overlay` should support generation of:

- per-project migration checklist
- project/platform responsibility split
- phased rollout order
- architecture debt backlog
- validation report showing remaining legacy bridges
- docs-facing “as-is -> target-state” summary

## Normative Runtime Boundaries

Усе нижче до секції `Reference Manifests` знову є normative contract material, але вже на рівні окремих runtime boundaries, а не migration metadata.

## `BiDi Federated Execution` Mini-Spec

`BiDi Federated Execution` is a first-class execution boundary where `Router` orchestrates graph flow, but project-owned runtimes execute project-owned tools over a bidirectional stream.

This is not an implementation detail. It is the canonical contract for sensitive, project-local, or sovereign code execution that must remain outside `ContextUnity` service runtime.

### Purpose

This mini-spec defines:

- which side owns orchestration vs execution;
- how federated tools are declared in project contract;
- how stream bootstrap and auth work at a contract level;
- what guarantees must hold for routing, ownership, and observability.

### Core principle

`Router` decides **what** tool call should happen.

The project executor decides **how** that tool is executed inside the project runtime.

`ContextUnity` must not absorb project-local execution just to make onboarding simpler.

### Ownership boundary

`Router` owns:

- graph orchestration;
- tool selection and permission checks;
- context/token propagation;
- request/response protocol;
- tracing correlation and execution records.

Project runtime owns:

- actual tool code;
- local secret access;
- local database/network access;
- process/runtime lifecycle;
- tool-side validation of project invariants.

### When BiDi is required

Federated execution should be the default when at least one of the following is true:

- tool accesses project-local databases or filesystems;
- tool needs project-held secrets that should not move into Router runtime;
- tool behavior is tightly coupled to project application code;
- compliance, PII, or sovereignty requires in-project execution;
- the same graph contract should work across multiple projects with project-specific executors.

### Contract surface in target schema

The stable contract lives in `router.tools[]` plus `router.federated_execution`.

Minimal shape:

```yaml
router:
  tools:
    - name: execute_medical_sql
      type: sql
      execution: federated

  federated_execution:
    enabled: true
    stream:
      required: true
      bootstrap: generated
      auth_mode: context_token
    executors:
      - executor_id: nszu-sql
        tool_names: [execute_medical_sql]
        runtime: python
        location: project
        entrypoint: chat.router_executor:serve
```

### Required invariants

- every tool with `execution: federated` must have `router.federated_execution.enabled: true`;
- every federated tool must map to exactly one declared executor;
- every declared federated executor must have `location: project`;
- Router may orchestrate federated tools, but must not re-host their business logic;
- project runtime may execute only tools explicitly granted by manifest/policy.

### Stream contract

At contract level, the stream must support:

- executor connection/bootstrap;
- tool invocation request from Router;
- tool result or structured error response from project;
- correlation ids for tracing;
- context token propagation;
- clean disconnect and retry semantics.

### Bootstrap modes

Allowed target-state bootstrap:

- `generated`

Meaning:

- operator/deployment artifacts generated from manifest provide the executor bootstrap configuration;
- project code should not hand-roll ad hoc bootstrap protocol per integration.

Migration-only bootstrap variants belong in `Migration Overlay`, not in the stable schema.

### Authentication and authorization

Required target-state auth mode:

- `context_token`

Rules:

- Router must propagate a valid `ContextToken`;
- project executor must validate token and tool permissions before executing the call;
- authorization must remain explicit and contract-driven, not inferred from network location;
- tenant scope must be preserved across the full request path.
- Detailed permission inheritance, AccessManager unification, manifest-driven authz generation, and tool authz derivation are defined in the [Authorization Plan](file:///home/oleksii/Projects/contextunity/plans/access_authorization_unification.plan.md).

### Error contract

Federated execution must return structured outcomes:

- `success`
- `tool_error`
- `auth_error`
- `transport_error`
- `timeout`

Rules:

- project-local failures must not be silently collapsed into generic graph failures;
- Router should preserve enough error structure for tracing and operator diagnosis;
- transport failure must be distinguishable from tool business failure.

### Observability contract

Required observability properties:

- request correlation id shared between Router and executor;
- tool invocation metadata recorded on Router side;
- executor identity visible in traces/logs;
- clear distinction between orchestration latency and project execution latency.

### Lifecycle semantics

BiDi execution is a live runtime capability, not a static registration blob.

Contract expectations:

- executor may reconnect without redefining the stable manifest;
- temporary executor unavailability is an operational condition, not a schema change;
- Router graph behavior should degrade predictably when a required federated executor is unavailable.

### Relationship to `Worker`

`BiDi Federated Execution` and `Worker` solve different problems.

- BiDi is for synchronous or graph-coupled project-owned execution behind Router orchestration.
- Worker is for durable, scheduled, long-running, or retry-managed workflows.

Decision rule:

- use `BiDi` when the graph needs a live project-owned tool call in-flow;
- use `Worker` when execution must outlive the graph step, survive retries independently, or be scheduled/orchestrated durably;
- use both when a Router graph triggers a project-local executor that then starts durable work through Worker under an explicit contract.

### Relationship to migration overlays

Overlay may describe:

- current startup registration of federated tools;
- current project bootstrap hacks;
- current env-based executor wiring;
- missing tracing/auth validation in existing integrations.

Overlay must not redefine the stable BiDi contract itself.

### Acceptance criteria for platform contract

The BiDi contract is considered stable enough when:

- `nszu`-style SQL execution is representable without startup-time ad hoc registration logic;
- `traverse`-style project-owned execution can be expressed without Router internal imports;
- a new project can attach a federated executor by filling manifest fields and generated bootstrap artifacts;
- project-local secrets and data stay project-side by default.

### Canonical outputs

This mini-spec should support generation of:

- executor bootstrap config
- Router-side registration projection
- operator runbook for executor deployment
- tracing/logging requirements
- verification checklist for auth, routing, and fallback behavior

## `Worker Adoption` Mini-Spec

`Worker` is a capability-based contract, not a mandatory part of every `ContextUnity` integration.

This mini-spec exists to prevent two opposite mistakes:

- forcing every project to adopt Worker before it needs durable orchestration;
- treating Worker as an unstructured future bucket for any code execution concern.

### Purpose

This mini-spec defines:

- when a project should declare `Worker` at all;
- what `disabled`, `trigger-only`, and `durable-orchestrator` mean;
- which fields are required at each maturity level;
- how `Worker` relates to `Router`, `BiDi`, and future sandbox execution.

### Core principle

`Worker` should enter the contract only when a project needs durable execution semantics.

If a project only needs live in-graph execution of project-owned code, that is a `BiDi Federated Execution` concern, not a `Worker` concern.

### Adoption ladder

Stable `v1alpha` target modes:

- `disabled`
- `trigger-only`
- `durable-orchestrator`

Roadmap-only, not stable target mode:

- `future-sandbox`

### `disabled`

Meaning:

- project does not rely on Worker in its stable integration contract;
- no workflow queues, schedules, or execution policies are required.

Use when:

- all needed execution happens synchronously or through project-local mechanisms;
- the project is integrating only Router/Brain/Shield capabilities for now.

Required shape:

```yaml
worker:
  mode: disabled
```

### `trigger-only`

Meaning:

- project can start known workflows and inspect their status;
- durable runtime exists, but the manifest surface remains intentionally small;
- scheduling and advanced orchestration policy are minimal or externalized.

Use when:

- project needs background or async work, but not a broad workflow platform contract;
- current adoption is mostly “start this known workflow” rather than “declare the full orchestration topology”.

Required fields:

- `mode`
- `workflows[]`

Per-workflow required:

- `workflow_type`
- `task_queue`
- `trigger`

Optional:

- `input_contract_ref`
- `ownership`

Minimal shape:

```yaml
worker:
  mode: trigger-only
  workflows:
    - workflow_type: harvest
      task_queue: harvester-tasks
      trigger: manual
```

### `durable-orchestrator`

Meaning:

- project explicitly declares durable workflow topology as part of its stable contract;
- queues, ownership, schedules, and execution policy become first-class manifest concerns.

Use when:

- workflows outlive individual graph steps or user requests;
- retry/idempotency/timeout semantics are contract-relevant;
- scheduled or multi-stage orchestration is part of normal project operation.

Required fields:

- `mode`
- `workflows[]`
- `execution_policy`

Optional:

- `schedules[]`

Per-workflow required:

- `workflow_type`
- `task_queue`
- `ownership`

Optional per-workflow:

- `input_contract_ref`
- `result_contract_ref`

Per-schedule required:

- `id`
- `workflow_type`
- `cron`
- `timezone`

Execution policy should cover:

- `retries`
- `timeouts`
- `idempotency`

### `future-sandbox`

This is not a stable `v1alpha` contract value.

It remains roadmap-only until `Worker` code execution becomes a real production contract with:

- security model;
- resource isolation model;
- input/output contract;
- tenancy and audit guarantees.

Until then:

- `future-sandbox` may appear in plans or overlays;
- it must not appear in stable target manifests.

### Ownership boundary

`Worker` owns:

- durable execution lifecycle;
- retries, timeouts, and idempotent orchestration semantics;
- scheduled or queued background work;
- workflow/task state visibility.

Project owns:

- business workflow definitions and inputs;
- worker-side activities executed in project or project-approved runtime;
- domain invariants and result interpretation.

`Router` owns:

- graph decisions that may trigger Worker usage;
- orchestration requests at graph level, not durable workflow internals.

### Decision rules: `BiDi` vs `Worker`

Use `BiDi` when:

- the graph needs a live tool call during graph execution;
- the result is needed immediately for the next graph step;
- execution should stay in project runtime and not become durable background work.

Use `Worker` when:

- work should continue independently after the initiating graph/request;
- retries/timeouts/idempotency are contract-significant;
- scheduling, long-running execution, or queue ownership matters.

Use both when:

- Router invokes a project-local executor in-flow;
- that executor or graph step explicitly starts durable work through Worker;
- each boundary remains separately declared and observable.

### Schema rules

- if `services.worker.enabled = false`, `worker` section may be omitted;
- if `services.worker.enabled = true`, `worker.mode` is required;
- `disabled` must not require workflow declarations;
- `trigger-only` must not require full schedule/policy topology;
- `durable-orchestrator` should be the only stable mode that requires execution policy as a first-class field.

### Migration guidance

Overlay may describe:

- current hidden Worker usage not yet declared in manifest;
- implicit queues or task names hardcoded in project code;
- partial adoption where workflows exist but contract semantics are unclear;
- planned migration from ad hoc background jobs into formal Worker contract.

Target schema should describe only the intended stable adoption level, not every historical intermediate state.

### Acceptance criteria for platform contract

The Worker contract is stable enough when:

- a project can honestly declare `disabled` without looking incomplete;
- `trigger-only` covers lightweight adoption without forcing orchestration over-modeling;
- `durable-orchestrator` can express real workflow ownership, schedules, and execution policy;
- Worker semantics are clearly separated from `BiDi` execution semantics.

### Canonical outputs

This mini-spec should support generation of:

- workflow registration/binding artifacts
- task queue and schedule projections
- operator runbook for workflow deployment and monitoring
- verification checklist for retries, timeouts, and idempotency
- docs-facing summary of project Worker maturity

## Target-State Examples

Reference manifests below are target-state examples that validate stable schema coverage. They are not migration overlays and must not be read as approval of legacy manifest shapes.

## Reference Manifests

Нижче 4 reference manifests потрібні не як фінальні production файли, а як тест того, що схема реально покриває живі інтеграції.

### 1. `nszu` reference manifest

```yaml
apiVersion: contextunity/v1alpha1
kind: ContextUnityProject

project:
  id: nszu
  name: NSZU
  tenant: nszu
  archetype: remote-router
  runtime_mode: service-integrated

services:
  router: { enabled: true }
  brain: { enabled: true }
  worker: { enabled: false }
  commerce: { enabled: false }
  shield: { enabled: true }
  zero: { enabled: true }

router:
  graph:
    id: nszu
    mode: template
    template: sql_analytics
    config_ref: router/sql_analytics.yaml

  tools:
    - name: execute_medical_sql
      type: sql
      execution: federated
      config_ref: router/tools/execute_medical_sql.yaml

  federated_execution:
    enabled: true
    stream:
      required: true
      bootstrap: generated
      auth_mode: context_token
    executors:
      - executor_id: nszu-sql
        tool_names: [execute_medical_sql]
        runtime: python
        location: project
        entrypoint: src/chat/stream_executor.py

  policy:
    allowed_tools: [execute_medical_sql]
    ai_model_policy_ref: router/ai_models.yaml
    prompts_ref: router/prompts/
    tracing_enabled: true

brain:
  tenant_scope: single
  capabilities: [search, memory_write, trace_write]
  knowledge_domains: [medical_reports]

worker:
  mode: disabled
```

Що перевіряє:

- `RegisterTools` + graph template + BiDi SQL можуть бути повністю описані без handwritten bootstrap;
- `Worker` справді може бути відсутнім без штучних секцій;
- project-side execution лишається всередині project boundary.

### 2. `traverse` reference manifest

```yaml
apiVersion: contextunity/v1alpha1
kind: ContextUnityProject

project:
  id: traverse
  name: Traverse
  tenant: traverse
  archetype: commerce-overlay
  runtime_mode: service-integrated

services:
  router: { enabled: true }
  brain: { enabled: true }
  worker: { enabled: true }
  commerce: { enabled: true }
  shield: { enabled: true }
  zero: { enabled: false }

router:
  graph:
    id: traverse-gardener
    mode: template
    template: gardener
    config_ref: router/gardener.yaml

  tools:
    - name: traverse_matcher
      type: custom
      execution: router-local
      config_ref: router/tools/traverse_matcher.yaml

commerce:
  overlay_mode: generated
  suppliers_ref: commerce/suppliers/
  taxonomy_ref: commerce/taxonomy/
  connectors:
    - id: sync_products
      runtime: project
      entrypoint: connectors/sync_products.py
    - id: push_admin
      runtime: project
      entrypoint: connectors/push_admin.py
  sync_flows:
    - id: product_sync
      direction: commerce_to_project
    - id: image_sync
      direction: project_to_commerce

worker:
  mode: disabled
  # NOTE (code-verified 2026-03-16): traverse does NOT use Worker/Temporal.
  # Harvester runs via CLI (harvester fetch, harvester transform).
  # Background jobs use Huey task runner, not ContextWorker.
  # trigger-only is an aspirational future state; current state is disabled.

integration:
  registration:
    mode: generated_bundle
  env:
    output: build/.env.example
  tasks:
    output: build/mise.tasks.toml
```

Що перевіряє:

- `commerce` справді може бути описаний як overlay/adapters model, а не через `PROJECT_DIR`/`sys.path`;
- `Worker` для `traverse` природно починається з `trigger-only`, а не вимагає відразу складної orchestration schema;
- проектні connectors залишаються у project repo, але стають manifest-addressable.

### 3. `pinkpony` reference manifest

```yaml
apiVersion: contextunity/v1alpha1
kind: ContextUnityProject

project:
  id: pinkpony
  name: PinkPony
  tenant: pinkpony
  archetype: remote-router
  runtime_mode: service-integrated

services:
  router: { enabled: true }
  brain: { enabled: true }
  worker: { enabled: true }
  commerce: { enabled: false }
  shield: { enabled: true }
  zero: { enabled: false }

router:
  graph:
    id: news-engine
    mode: template
    template: news_engine
    config_ref: router/news_engine.yaml

  policy:
    ai_model_policy_ref: router/ai_models.yaml
    prompts_ref: router/prompts/

worker:
  mode: durable-orchestrator
  # NOTE (code-verified 2026-03-16): pinkpony currently uses Temporal DIRECTLY
  # (temporalio SDK), NOT via ContextWorker gRPC service.
  # This manifest describes the TARGET state after migration to ContextWorker.
  # Migration overlay must capture: as_is.worker_usage: direct-temporal-bypass
  workflows:
    - workflow_type: news_pipeline
      task_queue: news-tasks
      trigger: scheduled
  schedules:
    - id: news-refresh
      workflow_type: news_pipeline
      cron: "*/15 * * * *"
      timezone: Europe/Kyiv
```

Що перевіряє:

- `pinkpony` вже має сенс як `Worker`-heavy project;
- навіть project з історично embedded-походженням повинен мати target-state manifest тільки в canonical remote form.

### 4. `tagrai` reference manifest

```yaml
apiVersion: contextunity/v1alpha1
kind: ContextUnityProject

project:
  id: tagrai
  name: Tagrai
  tenant: tagrai
  archetype: remote-router
  runtime_mode: service-integrated

services:
  router: { enabled: true }
  brain: { enabled: true }
  worker: { enabled: false }
  commerce: { enabled: false }
  shield: { enabled: true }
  zero: { enabled: false }

router:
  graph:
    id: tagrai-assistant
    mode: template
    template: tagrai_assistant
    config_ref: router/tagrai.yaml

  policy:
    ai_model_policy_ref: router/ai_models.yaml
    prompts_ref: router/prompts/

worker:
  mode: disabled
```

Що перевіряє:

- навіть для найстарішого project manifest має описувати тільки цільовий загальний контракт;
- не потрібно вигадувати `Worker` usage там, де його реально немає.

## What These Reference Manifests Prove

Якщо всі 4 приклади вкладаються в одну схему, то це означає:

- контракт уже достатньо широкий, щоб охопити реальні проєкти;
- контракт уже достатньо строгий, щоб відділити canonical modes від legacy modes;
- `BiDi federated execution` і `Worker` не лишаються “прибудовами”, а стають явними частинами моделі;
- `Workshop` у майбутньому зможе візуально збирати саме ці стани, а не вигадувати нову архітектуру поверх них.

## Schema Checklist

Нижче checklist потрібен для швидкої валідації manifest без читання всього плану.

### Scope of this checklist

Цей checklist описує саме `Target Schema`.
Міграційні винятки треба трактувати як overlay-правила, а не як частину постійного contract.

### Always required

- `apiVersion`
- `kind`
- `project.id`
- `project.name`
- `project.tenant`
- `project.archetype`
- `project.runtime_mode`
- `services`
- `integration`
- `secrets`

### Required for all target-state manifests

- `services.router.enabled` when project integrates through Router
- `router.graph`
- `router.policy`
- `integration.registration.mode`
- `integration.env.output`

### Required when Router is enabled

- `router.graph.id`
- `router.graph.mode`
- `router.tools` or an explicit empty list
- `router.policy`

### Required when any tool uses federated execution

- `router.federated_execution.enabled = true`
- `router.federated_execution.stream.required`
- `router.federated_execution.stream.bootstrap`
- `router.federated_execution.executors[]`
- for each federated tool:
  - `name`
  - `permission`
  - `execution: federated`
  - one mapped executor in `executors[]`

### Required when Brain is enabled

- `brain.tenant_scope`
- `brain.capabilities`

### Required when Commerce is enabled

- `commerce.overlay_mode`
- `commerce.connectors[]` or an explicit empty list
- `commerce.sync_flows[]` or an explicit empty list

### Required when Worker is enabled

- `worker.mode`

### Required when `worker.mode = trigger-only`

- `worker.workflows[]`
- for each workflow:
  - `workflow_type`
  - `task_queue`
  - `trigger`

### Required when `worker.mode = durable-orchestrator`

- `worker.workflows[]`
- `worker.schedules[]` or explicit empty list
- `worker.execution_policy`
- for each workflow:
  - `workflow_type`
  - `task_queue`
  - `ownership`

### Optional fields

- `project.ownership`
- `router.graph.config_ref`
- `router.tools[].config_ref`
- `brain.knowledge_domains`
- `worker.schedules`
- `worker.execution_policy`
- `commerce.suppliers_ref`
- `commerce.taxonomy_ref`
- `integration.tasks.output`
- `integration.docs.output`

### Migration overlay only

These should not be part of the stable target schema. They belong to migration overlays only.

- legacy archetype markers
- migration bridge markers
- compatibility flags
- manual migration step lists

### Forbidden patterns

- secret values in manifest
- raw project root path as integration API
- platform-side import paths into project code
- implicit tenant defaults
- hidden migration behavior inside the stable manifest
- `Worker` sections invented for projects that do not use Worker

## Formal Field Matrix

This matrix is the compact rule set for implementation and validation.

### Scope of the matrix

The matrix below describes the stable target schema, not the temporary migration overlay.

### `project`

- required:
  - `id`
  - `name`
  - `tenant`
  - `archetype`
  - `runtime_mode`
- optional:
  - `ownership`
- migration-overlay only:
  - legacy archetype aliases for current projects
  - temporary bridge/runtime labels

### `services`

- required:
  - service presence map for `router`, `brain`, `worker`, `commerce`, `shield`, `zero`
- optional:
  - per-service extra metadata later
- legacy-only:
  - none

### `router`

- required:
  - `graph`
  - `policy`
  - `tools`
- optional:
  - `federated_execution`
- migration-overlay only:
  - legacy embedded graph modes used only to describe current debt

### `brain`

- required when enabled:
  - `tenant_scope`
  - `capabilities`
- optional:
  - `knowledge_domains`
  - `embedding`
  - `storage_policy`
- legacy-only:
  - none

### `shield`

- required when enabled:
  - `secret_resolution`
  - `compliance_mode`

### `zero`

- required when enabled:
  - `pii_pipeline`
  - `anonymization_ref`

### `observability`

- required:
  - `health_probe`
  - `readiness_check_mode`
- optional:
  - `expected_tools`

### `worker`

- required when enabled:
  - `mode`
- optional:
  - `workflows`
  - `schedules`
  - `execution_policy`
- migration-overlay only:
  - none

Additional rule:

- `future-sandbox` is reserved roadmap vocabulary, not an active production target in the first stable schema.

### `commerce`

- required when enabled:
  - `overlay_mode`
- optional:
  - `suppliers_ref`
  - `connectors`
  - `taxonomy_ref`
  - `sync_flows`
  - `admin_extensions`
- migration-overlay only:
  - none, but raw path coupling is forbidden

### `integration`

- required:
  - `registration`
  - `env`
- optional:
  - `tasks`
  - `docs`
- migration-overlay only:
  - `compatibility`
  - manual migration steps

### `secrets`

- required:
  - `refs`
- optional:
  - grouping or policy metadata later
- migration-overlay only:
  - none

## Migration Overlay Model

Migration overlay is a separate descriptive layer for existing projects.

Anything like `embedded-router-legacy`, `transport-host-legacy`, `embedded-legacy`, `migration-bridge`, `legacy_bootstrap`, or similar compatibility markers belongs here only and must not appear in the stable target-state manifest.

Suggested shape:

```yaml
migration:
  as_is:
    archetype: transport-host-legacy
    notes:
      - direct Router package embedding
      - host app passes env/config into Router internals
  target:
    archetype: remote-router
    runtime_mode: service-integrated
  bridge:
    allowed_until: v1beta
    compatibility_flags:
      - legacy_bootstrap
    manual_steps:
      - replace direct embedding with generated bindings
      - remove host-specific Router config pass-through
```

Rules:

- overlay is optional and project-specific;
- overlay is not part of the stable runtime schema;
- overlay exists only while migrating current projects;
- once a project reaches target-state, its overlay should disappear.

## Project Migration Paths

Нижче зафіксовано не просто “що є”, а чіткий шлях `as-is -> target-state`.

### `nszu`

`as-is`

- project реєструє tools і graph через startup/bootstrap code;
- SQL виконується через BiDi stream у project process;
- Worker фактично не є важливим integration surface;
- contract уже близький до canonical, але зберігається в handwritten code.

`target-state`

- `remote-router`
- `service-integrated`
- generated Router registration bundle
- generated BiDi executor bootstrap config
- explicit prompt/model/tracing bindings in manifest
- `worker.mode = disabled`

`migration path`

1. Зняти поточний registration payload у manifest fields.
2. Згенерувати registration bundle замість handwritten bootstrap payload.
3. Згенерувати BiDi stream bootstrap config для `execute_medical_sql`.
4. Залишити project-side SQL execution у межі project process.
5. Прибрати startup-specific knowledge про Router із Django app lifecycle.

### `traverse`

`as-is`

- project сильно залежить від `ContextCommerce` через env/path coupling;
- project-specific connectors живуть у project repo, але платформа очікує їх через path hacks;
- Worker використовується фрагментарно і не як головний contract surface;
- частина flows фактично background-oriented, але не оформлена як чистий Worker contract.

`target-state`

- `commerce-overlay`
- `service-integrated`
- generated commerce overlay bundle
- project connectors declared explicitly in manifest
- `worker.mode = trigger-only` initially
- optional later move to `durable-orchestrator`

`migration path`

1. Винести project overlays, suppliers, connectors у `commerce` section.
2. Замінити `PROJECT_DIR` / `HARVESTER_CONFIG_DIR` / direct project imports на generated overlay artifacts.
3. Описати background tasks як explicit Worker triggers, а не hidden side effects.
4. Нормалізувати, що виконується project-side, а що йде через Worker.
5. Лише після стабілізації перевести частину flows у `durable-orchestrator`, якщо це реально потрібно.

### `pinkpony`

`as-is`

- project використовує embedded Router style;
- Worker логічно важливіший, ніж у `nszu` чи `tagrai`;
- integration boundary між project і Router зараз не є чисто service-based.

`target-state`

- `remote-router`
- `service-integrated`
- `worker.mode = durable-orchestrator`
- Router usage через canonical service contract

`migration path`

1. Явно описати поточний embedded state в migration overlay, а не в stable manifest.
2. Відокремити, що є Worker-owned orchestration, а що є Router-owned reasoning/runtime.
3. Зафіксувати news workflows, queues, schedules у `worker`.
4. Вивести Router coupling з in-process mode у generated integration contract.
5. Завершити міграцію в `service-integrated` і прибрати embedded Router dependence з production contract.

### `tagrai`

`as-is`

- project працює як transport host для embedded Router behavior;
- host app settings протікають у Router internals;
- Worker зараз не є суттєвою частиною інтеграції.

`target-state`

- `remote-router`
- `service-integrated`
- generated service bindings замість direct config pass-through
- `worker.mode = disabled`

`migration path`

1. Явно описати legacy host pattern у migration overlay.
2. Зафіксувати host/router coupling як migration debt, а не feature.
3. Замість env/TOML pass-through згенерувати Router-facing integration artifacts.
4. Прибрати direct Router package embedding із host app.
5. Перевести project на canonical platform contract без окремого tagrai-specific boot path.

## How To Read “As-Is” And “How It Should Be”

Для кожного project треба читати модель так:

- `target-state manifest`
  - canonical intended shape
- `migration overlay`
  - current integration shape, temporary bridges, discrete migration steps

Це важливо, щоб stable manifest залишався чистим deployment/runtime contract, а migration logic існувала окремо й могла зникнути після завершення переходу.

## Next Steps 1-6

Нижче зафіксовано implementation-ready execution order для кодування ядра і послідовної міграції project integrations.

### 1. Implement `ContextUnityProject` core schema

Мета:

- закодувати `ContextUnityProject` як typed schema model;
- додати validation rules для stable target-state contract.

Результат:

- schema model
- manifest parser
- validator
- canonical examples that pass validation
- rejection rules for migration-only fields inside stable manifest

Важливо:

- target-state only;
- без legacy migration fields усередині stable schema.

### 2. Implement `Migration Overlay` model

Мета:

- закодувати окрему model/schema для migration overlays;
- зробити legacy/project-specific migration semantics формально валідованими, але відділеними від stable manifest.

Результат:

- overlay model
- overlay validator
- explicit references from overlay to target manifest
- validation for `legacy_bridges`, `gaps`, `migration_path`, `acceptance`

Важливо:

- overlay optional;
- overlay project-specific;
- overlay має зникати після досягнення target-state.

### 3. Implement projection layer for generated artifacts

Мета:

- перетворити validated manifest models у runtime-facing generated artifacts;
- прибрати handwritten bootstrap payloads як primary integration mechanism.

Результат:

- `router registration bundle`
- `bidi federated execution bootstrap config`
- `commerce overlay bundle`
- `worker schedule/workflow bindings`
- `.env.example` / operator config fragments

Важливо:

- generator outputs мають бути derivable only from validated models;
- generated artifacts must not reintroduce project-path coupling.

### 4. Implement `Router extension unification`

Мета:

- звести `RegisterTools`, plugin manifests, dev overrides і generated registration bundles до одного implementation contract;
- прибрати конкуренцію між кількома способами підключення project integrations.

Результат:

- one production integration path for external projects
- compiled plugin/registration artifacts from manifest
- clear dev-only override story
- explicit mapping from manifest sections to Router runtime registration surfaces

Важливо:

- production path must be singular and explicit;
- embedding/override paths must be marked dev-only or migration-only.

### 5. Pilot migration: `nszu` then `traverse`

Мета:

- перевірити кодом, що schema + generators реально працюють на двох найважливіших archetypes;
- спочатку закрити clean remote Router case, потім Commerce-heavy overlay case.

Результат:

- `nszu` target manifest + overlay + generated registration/BiDi artifacts
- `traverse` target manifest + overlay + generated commerce/worker artifacts
- concrete remediation backlog for platform leakage discovered during migration

Важливо:

- `nszu` validates Router/BiDi path first;
- `traverse` validates Commerce/Worker/project-overlay path second.

### 6. Pilot migration: `pinkpony` then `tagrai`, then refresh `Workshop`

Мета:

- закрити два найважчі legacy migrations після стабілізації platform tooling;
- тільки після цього повертатися до `Workshop` як похідного integration product.

Результат:

- `pinkpony` target manifest + overlay + Worker-heavy migration path
- `tagrai` target manifest + overlay + removal of embedded Router host coupling
- `Workshop` as Integration Studio over already-working manifest/overlay/generator stack

Важливо:

- `Workshop` must stay downstream from runtime contract and generators;
- no `Workshop` refresh before platform and project pilots are proven.

## Recommended Immediate Order

Найближчий робочий порядок такий:

1. `ContextUnityProject` core schema
2. `Migration Overlay` model
3. artifact projections/generators
4. Router extension unification
5. `nszu` -> `traverse`
6. `pinkpony` -> `tagrai` -> `Workshop`

## Conflicting Plans Folded Into Unity Track

To stop older integration directions from competing with the canonical manifest, the following active plans are now intentionally grouped under `plans/unity/_in_progress` as reconciliation inputs:

- `plans/unity/_in_progress/high_deployment_orchestration.md`
- `plans/unity/_in_progress/high_federated_tool_execution.md`
- `plans/unity/_in_progress/high_idempotent_deploy_lxc_vps.md`
- `plans/unity/_in_progress/high_plugin_architecture.md`
- `plans/unity/_in_progress/cli_backends_integration.md`
- `plans/router/high_runtime_dispatcher_and_sandboxes.md` should join this group next
- `plans/unity/service-mesh-plan.md` should join this group next

`done` plans that still describe startup registration, handwritten project bootstrap, or project-specific integration flows remain as historical context only and must not be treated as the target onboarding contract.

The following plans can remain in place, but must be treated as manifest-dependent, not canonical integration sources:

- `plans/workshop/high_pipeline_factory_and_compiler.md`
- `plans/view/high_autonomous_control_panel.md`
- `plans/unity/high_contextdocs_mcp_server.md`
- `plans/shield/mid_grpc_tls_implementation.md`

## Sequential Migration Strategy & Execution Plan

Нижче наведено технічний опис змісту етапів міграції, оцінки складності та стратегію тестування.

### Cross-Plan Dependencies

| This plan's phase | Depends on (Security plan) | Nature |
|---|---|---|
| Phase 5: NSZU pilot | Security Phases 1-3 (core + SDK + Router) | NSZU needs `CU_PROJECT_SECRET` or session tokens before bootstrap works |
| Phase 5: NSZU pilot | Security Phase 4 (interceptor) | Per-project verification must be in place for pilot |
| Phase 6: PinkPony/Tagrai | Security Phase 7 (project migration) | Same `.env` and Ansible files touched |

| This plan's phase | Depends on (Authorization plan) | Nature |
|---|---|---|
| Phase 1-4: Schema + generators + Router unification | Authorization Phases 1-3 | Manifest authz surface and generated bundles must match the canonical authorization engine |
| Phase 5: NSZU pilot | Authorization Phase 4 | NSZU pilot must validate derived tool permissions, tenant binding and verified auth context |
| Phase 6: PinkPony/Tagrai | Authorization Phase 5 | Project manifest/overlay migration must move together with authz migration and runtime cleanup |

**Execution order:** Security Phases 1-4 + Authorization Phases 1-3 → This plan Phase 5 → Security Phase 7 + Authorization Phase 5 + This plan Phase 6

### Fundamental Execution Rules

1. **Test-Driven Schema Design:** Перед написанням логіки сервісів мають бути написані `rejection tests`, які "завалюють" невалідні маніфести.
2. **Double-Run Safety:** У фазі перемикання сервісів генерування нових бандлів має відбуватись паралельно зі старим механізмом реєстрації. Розрив старого механізму робиться лише після зеленого пайплайну на NSZU.
3. **Strict Sequencing:** Фаза 6 (PinkPony та Tagrai) **НЕ МОЖЕ** починатись до повного закриття Фази 5 і досягнення parity по ContextWorker (зокрема gRPC schedules).

### Critical Dependencies

- **ContextWorker Parity** (Блокує Фазу 6 — *PinkPony*): Перш ніж PinkPony мігрує, `ContextWorker` gRPC API повинен підтримувати створення розкладів (schedules), retry-політики та керування воркерами.
- **Commerce BiDi Tools Definition** (Блокує генератори в Phase 3): Платформа Commerce повинна бути повністю проаналізована та описана у формати `group: commerce-matcher`, щоб генератор вмів прокидати 15+ існуючих тулів як `federated / router-local`.

### Complexity & Testing Strategy per Phase

**Status legend:**
- ✅ Done = specified in the plan AND has code in the repository
- Pending = not yet implemented (may be specified in the plan)

| Phase | Complexity | Status | Tests |
|---|---|---|---|
| 1: Core Schema | M (Medium) | ✅ Done | Rejection tests for invalid manifests |
| 2: Migration Overlay | S (Small) | ✅ Done | Schema isolation, reference coupling, coverage |
| 3: Projection Layer | L (Large) | ✅ Done | Idempotency, snapshot testing, missing deps |
| 4: Router Extension | L (Large) | ✅ Done | Dynamic push, hash-idempotency, tenant isolation |
| 5: NSZU + Traverse | M (Medium) | Pending | E2E BiDi, commerce overlay verification |
| 6: PinkPony + Tagrai | XL (Extra Large) | Pending | Boundary enforcement, worker parity, service integration |

#### Phase 1 Testing: Rejection Tests (Negative)
- Fail parsing if: missing required fields, unqualified model names, conflicting policy refs, invalid worker mode, legacy markers in stable manifest.
- Positive: 4 reference manifests parse without warnings.

#### Phase 2 Testing: Schema Isolation
- `ContextUnityMigrationOverlay` doesn't interact with stable schema directly.
- Overlay invalid if `target_ref` points to non-existent manifest.
- Every `legacy_bridges` boolean must have a corresponding `gaps` item.

#### Phase 3 Testing: Idempotency & Snapshots
- Repeated generator runs produce identical output (no git diff).
- Generator outputs on 4 reference manifests locked as snapshots.
- Disabled `Worker` → no Temporal vars in `.env.example`.

#### Phase 4 Testing: Dynamic Push & Security
- `RegisterManifest` accepts valid JSON manifest and instanciates graphs/tools.
- Hash-idempotency: same manifest twice → skip re-initialization.
- Tenant isolation: reject if token tenant ≠ manifest tenant or Redis ownership mismatch.

#### Phase 5 Testing: E2E Pilots
- **NSZU:** SQL query from Chat UI works via generated BiDi bootstrap (not hardcoded `chat/apps.py`). Verify `executor_id: nszu-sql` in Router logs.
- **Traverse:** `sync_products.py` accesses commerce via generated overlay bundle (not `PROJECT_DIR`). Harvester finds taxonomy overlays.

#### Phase 6 Testing: Migration & Boundary
- **PinkPony:** grep-test: zero `from contextrouter.modules.*` / `from temporalio` imports. Worker parity: gRPC `StartWorkflow` = direct client behavior.
- **Tagrai:** app loads without env override injection into Router internals. Everything via generated registration bundle.
- **Workshop UI:** import `contextunity.project.yaml` and visualize state.

### Completion Log

- **Phase 1**: ✅ `ContextUnityProject` Pydantic models with exhaustive negative rejection tests integrated into `services/contextcore`.
- **Phase 2**: ✅ `ContextUnityMigrationOverlay` model with dependency coverage checks (legacy bridges vs gaps vs blocking) integrated into `services/contextcore`.
- **Phase 3**: ✅ Initial `ArtifactGenerator` implemented in `services/contextcore/src/contextcore/manifest/generators.py`. Transforms `nszu` test payload into Router Registration, BiDi Bootstrap, and Worker Bindings. Note: lives in Core (not Router/Workshop) because SDK-side compilation runs in project process.
- **Phase 4**: ✅ Dynamic Push Architecture via `RegisterManifest` gRPC RPC. Manifest Idempotency (Hash Deduplication in Redis) and strict 3-Layer Tenant Isolation.

**Highest-risk remaining items:** 
1. **Traverse commerce overlay:** NSZU pilot is low-risk (proven end-to-end). 
   Traverse requires `generate_commerce_overlay_bundle()`. **Missing spec:** 
   The generator must output `commerce_overlay.json` containing: 
   `{"harvester_config_dir": "...", "taxonomy_overlays": [...], "brand_seed": [...]}`. 
   Recommend: Write Traverse reference manifest and overlay spec BEFORE Phase 5.
2. **Race condition on startup:** Concurrent `contextrouter` instances may trigger
   concurrent `PutSecret` calls to Shield. Shield's `project_secrets` table MUST 
   have UPSERT semantics (`ON CONFLICT (project_id, provider) DO UPDATE`).

---

## Phase 1: Define The Canonical Contract

Ціль: зафіксувати `ContextUnityProject` schema до будь-якої міграції runtime.

Опрацювати і описати в плані/спеці:

- поля manifest-а для 4 типів інтеграції, які вже існують у коді:
  - remote Router project (`nszu`)
  - Commerce overlay project (`traverse`)
  - embedded Router thin client (`pinkpony`)
  - transport-only host with embedded Router package (`tagrai`)
- projection targets:
  - `router registration bundle`
  - `bidi executor bootstrap bundle`
  - `router plugin manifest` when needed
  - `commerce overlay bundle`
  - `worker schedule/workflow bundle`
  - `env/example/task projections`

Окремо в цій фазі потрібно зафіксувати:

- які graph/tool scenarios є `federated by design`;
- як manifest описує project-side executor і stream lifecycle;
- як manifest описує `Worker` у випадках `unused`, `trigger-only`, `durable-orchestrator`.

Опорні джерела:

- [plans/workshop/high_pipeline_factory_and_compiler.md](/home/oleksii/Projects/contextunity/plans/workshop/high_pipeline_factory_and_compiler.md)
- [plans/unity/_in_progress/high_plugin_architecture.md](/home/oleksii/Projects/contextunity/plans/unity/_in_progress/high_plugin_architecture.md)
- [docs/projects.md](/home/oleksii/Projects/contextunity/docs/projects.md)

## Phase 2: Normalize Router Extension Story

Ціль: об'єднати `plugin.yaml`, `RegisterTools`, `override_path` і direct embedding у зрозумілу модель.

Рішення в плані:

- визначити один production path для external project integration;
- відділити dev-only embedding/override mode від production runtime contracts;
- узгодити, коли генерується `plugin.yaml`, а коли генерується registration bundle;
- перенести plugin loading model з “ще один шлях підключення” в “compiled artifact of project manifest”.

Окрема умова цієї фази:

- `BiDi federated execution` треба трактувати як primary execution model для project-owned tools, а не як побічний transport detail.

Ключові файли:

- [services/contextrouter/src/contextrouter/core/plugins.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/core/plugins.py)
- [services/contextrouter/src/contextrouter/core/registry.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/core/registry.py)
- [services/contextrouter/src/contextrouter/cli/app.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/cli/app.py)

## Phase 3: Remove Platform Leakage From Service Contracts

Ціль: прибрати проектні defaults і path-based coupling із shared services.

Потрібно окремо пропрацювати в плані:

- tenant identity only from validated runtime context/token;
- заборона project-specific defaults у shared services;
- заміна env/path hooks на typed artifact loading;
- винесення registration/secrets sync зі startup side effects в explicit integration lifecycle.

Також:

- прибрати неявні припущення, що project code виконується всередині `ContextUnity`;
- зафіксувати, що project-owned execution іде або через BiDi executor, або через явно описаний Worker binding, але не через path imports у shared services.

Ключові файли:

- [services/contextcommerce/src/pim/apps.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/pim/apps.py)
- [services/contextcommerce/src/harvester/registry.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/harvester/registry.py)
- [services/contextcommerce/src/pim/views/products/attributes.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/pim/views/products/attributes.py)
- [services/contextcore/src/contextcore/sdk/router_client.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/sdk/router_client.py)

## Phase 4: Migrate Existing Projects In A Safe Order

### 4.1 `nszu` First

Чому перший:

- найчистіший remote integration contract;
- один graph template, один BiDi SQL tool, зрозумілий tenant/security model;
- найменше commerce/path coupling.

Що має дати міграція:

- manifest, який повністю відтворює поточний registration payload;
- generated registration artifact замість handwritten bootstrap;
- formalized BiDi executor contract для `execute_medical_sql`;
- formalized prompt/model/shield bindings.

Опорні файли:

- [src/chat/apps.py](/home/oleksii/Projects/cu-projects/nszu/src/chat/apps.py)
- [src/chat/router_client.py](/home/oleksii/Projects/cu-projects/nszu/src/chat/router_client.py)
- [docs/chat-architecture.md](/home/oleksii/Projects/cu-projects/nszu/docs/chat-architecture.md)

### 4.2 `traverse` Second

Чому другий:

- найскладніший кейс project-overlay над `ContextCommerce`;
- саме він примусить manifest охопити harvester/config/connectors/tasks/model policy.

Що має дати міграція:

- project manifest + generated commerce overlay;
- ліквідацію залежності від `PROJECT_DIR`, `HARVESTER_CONFIG_DIR`, `CONTEXTCOMMERCE_SYNC_PRODUCTS_PATH` як публічного API;
- явний поділ між federated project-side execution та optional Worker-backed background flows;
- формалізацію matcher/gardener/wiki model policy.

Опорні файли:

- [.mise.toml](/home/oleksii/Projects/cu-projects/traverse/.mise.toml)
- [README.md](/home/oleksii/Projects/cu-projects/traverse/README.md)
- [connectors/sync_products.py](/home/oleksii/Projects/cu-projects/traverse/connectors/sync_products.py)
- [services/contextcommerce/src/pim/apps.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/pim/apps.py)

### 4.3 `pinkpony` Third

Чому третій:

- це перший важливий контрприклад: проект декларує сервісне використання, але реально імпортує Router graph напряму;
- він допоможе чітко відмежувати `embedded-brain dev mode` від `service-runtime mode`.

Що має дати міграція:

- переведення `pinkpony` на canonical service-based Router execution;
- formalized Worker/Temporal integration contract.

Опорні файли:

- [README.md](/home/oleksii/Projects/cu-projects/pinkpony/README.md)
- [.env.example](/home/oleksii/Projects/cu-projects/pinkpony/.env.example)
- [src/pinkpony/core/router.py](/home/oleksii/Projects/cu-projects/pinkpony/src/pinkpony/core/router.py)
- [src/pinkpony/config.py](/home/oleksii/Projects/cu-projects/pinkpony/src/pinkpony/config.py)

### 4.4 `tagrai` Fourth

Чому четвертий:

- це історично перший project, створений у часи, коли фактично існував лише Router, тому він найбільше закріплює legacy embedded integration pattern;
- саме тому його потрібно не просто адаптувати, а цілеспрямовано переписати на загальний manifest-driven contract, щоб він перестав бути окремим special case для host/router coupling.

Що має дати міграція:

- rewrite з embedded-router bootstrap на загальний contract;
- чіткий host/service contract замість прямого прокидування Router internals;
- manifest-driven binding для assets/RAG/model/runtime settings без окремого tagrai-specific boot path.

Опорні файли:

- [README.md](/home/oleksii/Projects/cu-projects/tagrai/README.md)
- [apps/api/README.md](/home/oleksii/Projects/cu-projects/tagrai/apps/api/README.md)
- [apps/api/src/main.py](/home/oleksii/Projects/cu-projects/tagrai/apps/api/src/main.py)
- [apps/api/src/core/app_settings.py](/home/oleksii/Projects/cu-projects/tagrai/apps/api/src/core/app_settings.py)

## Deliverables This Plan Should Produce

- canonical `ContextUnityProject` schema and section taxonomy
- documented runtime boundary between platform and projects
- explicit `BiDi federated execution` contract model
- explicit `Worker` coverage model for `disabled`, `trigger-only`, `durable-orchestrator`, `future-sandbox`
- migration matrix for the 4 current projects
- antipattern remediation backlog grouped by service
- responsibility map per service
- compatibility strategy: what remains legacy, what becomes generated, what becomes forbidden
- phased roadmap: schema first, compiled artifacts second, project migrations third

## Workshop As Future Service

Після уніфікації project connection contract `Workshop` можна безпечно повернути до початкової ідеї окремого онлайн-сервісу.

### Updated concept

`ContextWorkshop` має стати не генератором нової архітектури, а `Integration Studio`:

- візуально налаштовує агента;
- підключає project, API, data source, service capability;
- валідовує сумісність із platform contract;
- на виході генерує чіткий `contextunity.project.yaml` і похідні integration artifacts.

### Service modes

- `visual mode`
  - UI builder для graph/tool/service configuration
- `operator mode`
  - review, validation, diff, migration assistance
- `compiler mode`
  - export YAML + generated bundles
- `migration mode`
  - intake existing project and reconstruct probable manifest from current code/config

### Why this ordering matters

Якщо будувати `Workshop` раніше, він почне вигадувати власну модель integration.
Якщо спочатку стабілізувати project contract, тоді `Workshop` стане прозорим UX-шаром над already-canonical architecture.

### Workshop should eventually consume

- canonical schema from the project integration track;
- service capability descriptors from `ContextUnity`;
- federated execution descriptors for Router-to-project delegation;
- Worker capability descriptors and maturity levels;
- compatibility rules for legacy project archetypes;
- migration helpers for `nszu`, `traverse`, `pinkpony`, `tagrai`.

### Workshop should eventually produce

- validated YAML contract;
- preview of generated Router/Commerce/Worker artifacts;
- operator-facing checklist for required secrets/env/runtime prerequisites;
- migration diff: `current project state -> target contract`.

## Acceptance Criteria

- можна пояснити onboarding нового проекту без посилання на 5 різних механізмів інтеграції;
- runtime boundary між `ContextUnity` і project repo описаний так само чітко, як і сам manifest;
- tenant, tool registration, model policy, secrets, tasks і service bindings описуються в одному manifest без дублювання runtime semantics;
- `BiDi federated execution` описаний як first-class contract, а не як incidental implementation detail;
- `Router`, `Commerce`, `Worker` більше не вимагають project-specific hardcoded defaults;
- `ContextUnity` лишається reusable platform, а не набором project-specific boot paths;
- `nszu` і `traverse` round-trip-яться через manifest без втрати поточної поведінки;
- `Worker` можна підключати поступово і явно, без вимоги заповнювати штучні workflow sections для кожного project;
- `pinkpony` і `tagrai` мають чіткий шлях міграції на service-based runtime, а embedded-host/embedded-router лишаються лише migration debt, не target contract;
- `Workshop` допомагає стандартизувати інтеграцію, але не підміняє runtime contracts.

## Addendum: Code-Verified Current State (2026-03-16)

Нижче зафіксовані результати code verification проти реального коду проектів. Ці знахідки доповнюють plan і повинні бути враховані при імплементації schema та migration overlays.

### A. Factual Corrections to As-Is State

#### A.1 PinkPony: Direct Temporal, NOT ContextWorker

PinkPony використовує `temporalio` SDK напряму:

```python
# pinkpony/workflows/worker.py
async def run_worker():
    client = await Client.connect(temporal_host)
    worker = Worker(client, task_queue="news-tasks", ...)

# pinkpony/__main__.py
client = await Client.connect(temporal_host)
await client.create_schedule(...)
```

PinkPony **не імпортує** `worker_pb2`, не викликає `StartWorkflow` через gRPC, не використовує ContextWorker service API.

Міграційний overlay повинен зафіксувати:

```yaml
as_is:
  worker_usage: direct-temporal-bypass
gaps:
  - id: pinkpony-temporal-to-contextworker
    title: Перевести pinkpony з bare Temporal на ContextWorker gRPC
    severity: medium
    owner: shared
```

#### A.2 PinkPony: Deep Internal Router Imports

PinkPony — не "thin client". Код має 8 глибоких internal imports:

- `contextrouter.modules.models.registry` (model_registry)
- `contextrouter.modules.models.types` (ModelRequest, TextPart)
- `contextrouter.core.get_core_config`
- `contextrouter.cortex.graphs.news_engine.harvest.json_parser`
- `contextrouter.cortex.graphs.news_engine.agents.language_tool` (3 functions)
- `contextrouter.cortex.graphs.news_engine.build_news_engine_graph`

Ці imports живуть у `parallel_reporters.py` (594+ рядків) і `router.py`.

Міграційний overlay повинен зафіксувати:

```yaml
as_is:
  integration_style: deep-embedded-router
  graph_embedding: package-import-with-internal-modules
  router_internal_touchpoints: 8
gaps:
  - id: pinkpony-extract-parallel-reporters
    title: Витягнути parallel_reporters з Router internal imports на service boundary
    severity: high
    owner: project
    evidence:
      - src/pinkpony/core/parallel_reporters.py (8 from contextrouter imports)
      - src/pinkpony/core/router.py (1 from contextrouter import)
```

#### A.3 Traverse: Zero Worker Usage

Traverse **не використовує** Worker/Temporal на жодному рівні:
- Harvester запускається через CLI (`harvester fetch`, `harvester transform`)
- Gardener — через Django management command (`gardener_all`)
- Background jobs використовують Huey task runner
- `grep -r "StartWorkflow\|TemporalClient\|temporal" traverse/` → нуль результатів

Reference manifest виправлено на `worker.mode: disabled`.

#### A.4 Tagrai: 25+ Deep Router Imports

Tagrai має 25+ файлів з `from contextrouter` imports:

| File | Imports |
|------|----------|
| `main.py` | `get_core_config`, `Config.load()`, `set_core_config()`, RAG modules |
| `services/chat/rag_connect.py` | `UserCtx`, `stream_agent`, RAG settings |
| `services/chat/streams/stateful_run.py` | `trace_context`, `AguiMapper` |
| `services/chat/streams/stateful_turn.py` | `trace_context`, `AguiMapper` |
| `services/chat/streams/stateless.py` | `trace_context`, `AguiMapper` |
| `services/chat/event_processing/tool_events.py` | `AguiMapper` |
| `services/title.py` | `get_core_config`, `model_registry` |
| `adapters/agui/formatters.py` | `format_citations_to_ui` |
| `telegram/utils.py` | `trace_context`, `stream_agent` |
| `core/app_settings.py` | contextrouter config references |

Масштаб embedding значно більший ніж описано в плані.

### B. Доповнення до Schema

#### B.1 Graph Template Registry

Available templates hardcoded у `registration.py:266-291`:

```python
if template == "sql_analytics": ...
elif template == "gardener": ...
elif template == "dispatcher": ...
elif template == "rag_retrieval": ...
else: raise ValueError("Unknown graph template")
```

Schema повинна або:
1. Включити `allowed_templates` enum: `sql_analytics`, `gardener`, `dispatcher`, `rag_retrieval`
2. Або мати extensible template registry model для dynamic template addition

Додатково важливо розрізняти:
- **Template graphs** (RegisterTools → per-project, namespaced `project:{id}:{name}`)
- **Static graphs** (`@register_graph` → global: `commerce`, `rlm_bulk_matcher`, `news_engine`, `analytics`, `tool_executor`, `self_healing`)

Project manifest описує тільки template graphs.

#### B.2 Commerce як BiDi Tool Provider

Commerce реєструє **15 BiDi tools** через `RegisterTools` (з `pim/apps.py`):

**Matcher:** `bulk_link_products`, `export_unmatched_products`, `export_catalogs_as_parquet`, `export_site_products`, `export_taxonomies`, `export_manual_matches`, `export_matcher_brands`, `report_matcher_progress`, `heuristic_semantic_match`

**Harvester:** `fetch_vendor_data`, `transform_raw_data`, `save_to_catalog`

**Gardener:** `export_normalized_examples`, `export_products_for_normalization`, `update_normalized_products`

Всі виконуються через BiDi stream executor (`src/mcp/stream_executor.py`).

Це означає:
- `commerce` секція manifest'а описує overlay/adapters model
- Але **Commerce tools** мають бути описані у `router.tools[]` з `execution: federated`
- Manifest потрібно або:
  - Дозволити `commerce` секції генерувати `router.tools[]` entries automatic
  - Або явно перераховувати commerce tools у `router.tools[]`

Пропонований shape:

```yaml
router:
  tools:
    - group: commerce-matcher
      source: commerce
      execution: federated
      tools:
        - name: bulk_link_products
        - name: export_unmatched_products
        # ...
    - group: commerce-harvester
      source: commerce
      execution: federated
      tools:
        - name: fetch_vendor_data
        - name: transform_raw_data
        - name: save_to_catalog
    - group: commerce-gardener
      source: commerce
      execution: federated
      tools:
        - name: export_products_for_normalization
        - name: update_normalized_products
        - name: export_normalized_examples
```

#### B.3 Brain Embedding Contract

Brain використовує `all-MiniLM-L6-v2` за замовчуванням (у `contextbrain/service/nlp.py:297`).

Пропонована розширена секція:

```yaml
brain:
  tenant_scope: single
  capabilities: [search, memory_write, trace_write, graph_query]
  knowledge_domains: [medical_reports]
  embedding:
    model: all-MiniLM-L6-v2  # Brain default, project може override
  storage_policy:
    retention_days: 90
```

#### B.4 Shield/Zero Contract Blocks

Shield використовується для:
- Secret resolution per provider (`{tenant}/api_keys/{provider}`)
- API key auto-sync при registration (nszu, commerce обидва)

Zero використовується для:
- PII anonymization (nszu critical — two-database pattern)

Пропоновані секції:

```yaml
shield:
  secret_resolution: true
  compliance_mode: standard  # або strict

zero:
  pii_pipeline: true
  anonymization_ref: zero/pipeline.yaml
```

#### B.5 Schema Versioning Strategy

Пропоновані правила:
- `v1alpha` — breaking changes дозволені
- `v1beta` — тільки additive changes, deprecations дозволені
- `v1` — stable contract, зміни через version bump

#### B.6 Health / Readiness / Testing Contracts

```yaml
observability:
  health_probe: true
  readiness_check_mode: stream  # або poll
  expected_tools: [execute_medical_sql]

integration:
  testing:
    mock_mode: true  # local dev без живих services
    validation_command: contextunity validate manifest.yaml
```

### C. Worker Adoption Ladder — уточнення

Поточна реальність по проектах:

| Project | Worker usage (as-is) | Plan says | Correction |
|---|---|---|---|
| nszu | none | disabled | ✅ correct |
| traverse | none (CLI + Huey) | trigger-only | ❌ should be disabled |
| pinkpony | direct Temporal SDK | durable-orchestrator | ⚠️ aspirational, needs overlay |
| tagrai | none | disabled | ✅ correct |

Жоден проект зараз не використовує ContextWorker gRPC service (`StartWorkflow`, `GetTaskStatus`). Worker adoption ladder описує aspirational target state, not current integration reality.

Migration overlay enum потребує додаткового значення:

```yaml
# Allowed as_is.worker_usage values:
- unused           # nszu, tagrai, traverse
- direct-temporal  # pinkpony (bypass ContextWorker)
- trigger-only     # (future)
- partial-orchestrator  # (future)
```

### D. Corrected Migration Overlay для PinkPony

```yaml
apiVersion: contextunity/v1alpha1
kind: ContextUnityMigrationOverlay

target_ref: contextunity.project.yaml

project:
  id: pinkpony

as_is:
  integration_style: deep-embedded-router
  runtime_mode: embedded-legacy
  graph_embedding: package-import-with-internal-modules
  tool_execution: router-local
  worker_usage: direct-temporal  # NOT via ContextWorker gRPC
  secret_bootstrap: env-only
  model_config_style: inline-code

legacy_bridges:
  embedded_router_runtime: true
  direct_temporal_bypass: true
  router_internal_imports: true

gaps:
  - id: extract-parallel-reporters
    title: Витягнути parallel_reporters з Router internal imports
    severity: high
    owner: project
    current_state: 8 internal contextrouter imports in parallel_reporters.py
    target_state: Zero internal imports; use service boundary only

  - id: migrate-temporal-to-contextworker
    title: Перевести з bare Temporal SDK на ContextWorker gRPC
    severity: medium
    owner: shared
    current_state: Direct temporalio Client.connect() in workflows/worker.py
    target_state: ContextWorker gRPC API (StartWorkflow, GetTaskStatus)

  - id: remove-embedded-graph-import
    title: Прибрати direct import build_news_engine_graph
    severity: high
    owner: project
    current_state: from contextrouter.cortex.graphs.news_engine import build_news_engine_graph
    target_state: Graph invoked through Router gRPC service

migration_path:
  phases:
    - id: phase-1-service-boundary
      goal: Replace all 8 internal contextrouter imports with service calls
      changes:
        - Extract model_registry usage → Router service API or config
        - Extract json_parser usage → project-local utility
        - Extract language_tool usage → project-local or Router service
      done_when:
        - Zero `from contextrouter.modules.*` imports in project code
        - Zero `from contextrouter.cortex.*` imports in project code

    - id: phase-2-temporal-migration
      goal: Migrate from bare Temporal to ContextWorker gRPC
      depends_on: ContextWorker feature parity for schedules and workflows
      changes:
        - Replace temporalio Client.connect with ContextWorker StartWorkflow
        - Register workflow types through manifest
      done_when:
        - No direct temporalio SDK imports in project code
        - Workflows triggered and monitored through ContextWorker

acceptance:
  done_when:
    - No contextrouter internal imports remain
    - No bare temporalio SDK usage
    - All execution goes through Router gRPC or ContextWorker gRPC
    - Target manifest fully describes integration without legacy bridges
```

## Post-Migration Cleanup

> **Completed:** Legacy `_ENV_FALLBACKS` from `contextcore/sdk/config.py` have already been removed.
>
> The security cleanup (March 2026) removed all legacy env var fallbacks:
> - `CONTEXT_BRAIN_URL` → `CONTEXTBRAIN_GRPC_URL` (canonical)
> - `CONTEXT_ROUTER_URL` → `CONTEXTROUTER_GRPC_URL` (canonical)
> - `CONTEXT_WORKER_URL` → `CONTEXTWORKER_GRPC_URL` (canonical)
> - `CONTEXT_BRAIN_MODE` → `CONTEXTBRAIN_MODE` (canonical)
> - All `SECURITY_ENABLED` / `SIGNING_BACKEND` toggles removed (security always on)
>
> NSZU cleanup (March 2026): migrated to `ProjectBootstrapConfig.from_env()`,
> project_id sourced from manifest, 11 legacy model/fallback settings removed.
