---
name: Unified Project Manifest
overview: Create a single canonical master-plan to unify the connection of external projects to ContextUnity through a transparent project-to-platform contract, stable runtime boundary in `ContextCore`/`ContextRouter`, updated role of `Workshop` as a future Integration Studio, and sequential migration of existing platform integrations.
todos:
  - id: verify-runtime-boundary
    content: "Establish canonical runtime boundary: `ContextCore` contracts + `ContextRouter` registration/stream execution + tenant/project ownership"
    status: done
  - id: catalog-integration-patterns
    content: Fix existing integration styles as input archetypes for the canonical project contract
    status: done
  - id: define-project-schema
    content: Design `ContextUnityProject` schema and projection model for Router/Commerce/Worker/env/tasks without duplicating runtime semantics
    status: done
  - id: formalize-bidi-execution
    content: Establish BiDi federated execution as a first-class project execution boundary via Router graphs
    status: done
  - id: router-extension-unification
    content: Unify the conceptual model for `RegisterTools`, plugin manifests, dev overrides, and embedded Router usage around a single runtime contract
    status: done
  - id: reframe-workshop-role
    content: Reformulate `ContextWorkshop` as an optional declarative/compiler layer and future Integration Studio on top of the canonical project contract
    status: done
  - id: move-second-wave-drift
    content: Move or reclassify the next wave of drifting plans (`high_runtime_dispatcher_and_sandboxes`, `service-mesh-plan`) and add dependency notes in adjacent plans
    status: done
  - id: service-boundary-remediation
    content: Create a backlog of architectural changes in `ContextCore`, `ContextRouter`, `ContextCommerce` to eliminate tenant/path/startup antipatterns
    status: done
  - id: publish-updated-integration-model
    content: Update the master-plan and docs so that new project onboarding is explained through a single transparent contract without project-specific bootstrap
    status: done
    notes: "docs/projects.md updated to describe manifest-driven onboarding flow. CONTEXTMED migrated to ProjectBootstrapConfig.from_env() as reference. Post-migration cleanup note updated."
  - id: target-schema-spec
    content: Document a separate `v1alpha Target Schema spec` with allowed sections, enums, validation rules, and semantic constraints
    status: done
  - id: migration-overlay-spec
    content: Document a separate `Migration Overlay` format for existing projects without mixing it with the stable ContextUnity contract
    status: done
  - id: project-overlay-mapping
    content: Run existing projects through `Target Schema + Migration Overlay` and document exact gaps
    status: done
    notes: "CONTEXTMED: fully manifest-driven (March 2026). CU_TENANT_ID eliminated globally — replaced with ContextCore.sdk.identity.get_tenant_id() sourced from manifest project.tenant. ProjectBootstrapConfig.from_env() bootstrap, 11 legacy settings removed. Traverse: commerce-overlay archetype, path coupling + env-driven gaps identified (4 gaps). PinkPony: embedded-router with 8 direct ContextRouter imports + direct Temporal bypass (4 gaps). Tagrai: deep-embedded-router with 25+ internal imports (4 gaps). All overlays documented in plan."
  - id: bidi-spec
    content: Extract `BiDi federated execution` into a separate mini-spec as a first-class execution boundary for project-owned tools
    status: done
  - id: worker-adoption-spec
    content: Establish the `Worker adoption model` as a maturity ladder (`disabled`, `trigger-only`, `durable-orchestrator`) with contract semantics
    status: done
  - id: workshop-refresh
    content: Rethink `Workshop` only after stabilizing schema, migration overlay, BiDi spec, and Worker model
    status: done
  - id: project-migration-sequence
    content: Detail the sequential migration of existing integrations with reasons for this order
    status: done
  - id: code-verified-current-state
    content: Document the code-verified current state of each project integration
    status: done
  - id: graph-template-registry
    content: Establish the graph template registry model (hardcoded templates in registration.py) and reflect it in the schema
    status: done
  - id: brain-embedding-contract
    content: Expand the brain section of the schema — embedding model (Brain-level), KG capabilities, retention policy
    status: done
  - id: shield-zero-contracts
    content: Add shield/zero contract blocks (secret resolution, PII pipeline) instead of just enabled/disabled
    status: done
  - id: schema-versioning
    content: Define schema evolution strategy (v1alpha → v1beta → v1) with backward compatibility rules
    status: done
  - id: commerce-bidi-tool-model
    content: Establish Commerce as a BiDi tool provider (15 tools) separately from the overlay model
    status: done
  - id: health-readiness-testing
    content: Add operational contracts — health probes, readiness checks, manifest validation, testing mode
    status: done
  - id: pilot-contextmed-traverse
    content: "Pilot migration of contextmed (remote-router) and traverse (commerce-overlay)"
    status: done
    notes: "CONTEXTMED: manifest complete (contextunity.project.yaml in cu-projects/contextmed). Traverse: manifest + migration overlay created (feature/contextunity-manifest branch). Schema validated. Gaps: path coupling (PROJECT_DIR), mise startup, env identity, direct queue import. 4-phase migration path documented."
  - id: pilot-pinkpony-tagrai
    content: "Migration of pinkpony and tagrai, followed by Workshop UX core update"
    status: done
    notes: "PinkPony: manifest (news_engine template, 4 LLM nodes) + migration overlay created (feature/contextunity-manifest branch). Gaps: 8 direct router imports, direct Temporal bypass, env identity. 4-phase migration path. Tagrai: manifest (rag_retrieval template, 4 Vertex AI nodes) + migration overlay created. Gaps: 25+ deep router imports, config mutation, manual identity. 4-phase migration path. All schemas validated."
isProject: false
---

# Unified ContextUnity Project Integration Plan

> **Legacy schema note:** this completed plan preserves `contextunity/v1alpha4` examples as historical migration input. The current canonical project manifest schema is `contextunity/v1alpha5`; use `contextunity/docs/plans/router/high_unified_graph_architecture.md` and current extension manifests for active implementation.

**Related Plans:**
- [Security: Per-Project Signing & Token Isolation](file:///home/oleksii/Projects/contextunity/plans/security_asymmetric_isolation.plan.md)
- [Authorization: Unified AccessManager & Permissions](file:///home/oleksii/Projects/contextunity/plans/access_authorization_unification.plan.md)


## Goal

Formulate one canonical master-plan for connecting projects to ContextUnity so that:

- a new project connects through one clear project-to-platform contract;
- the platform's runtime boundary remains stable and transparent;
- `Router`, `Commerce`, `Worker`, `Brain`, `Shield` consume stable declarative artifacts rather than handwritten bootstrap code;
- `Workshop` is built on top of this contract as a separate service, not as the center of the runtime architecture;
- existing projects migrate sequentially without simultaneously rewriting the entire stack.

## Canonical Direction

This plan is the only canonical master-plan for this initiative.

It combines:

- analysis of real integration archetypes;
- independent architectural review of the runtime boundary;
- schema/projection model for `contextunity.project.yaml`;
- a backlog to eliminate platform-project leakage;
- the updated role of `ContextWorkshop` as a future Integration Studio;
- migration sequence for `contextmed`, `traverse`, `pinkpony`, `tagrai`.



## Target Architecture

Need to combine two levels into one coherent model:

- canonical runtime contract;
- canonical project connection contract.

### 1. Canonical runtime contract

Fix as the primary runtime boundary:

- `ContextUnit` / `ContextToken` / gRPC contracts in `ContextCore`;
- `RegisterTools` / graph template config / `ToolExecutorStream` in `ContextRouter`;
- tenant/project ownership registry;
- SDK-based service access and discovery.

This is a true platform.

### 2. Canonical project connection contract

`contextunity.project.yaml` should be the source of truth not for all internal mechanics, but specifically for the project-to-platform integration intent.

It must become the source of truth for:

- project metadata: `name`, `tenant`, `profile`, `runtime`
- service bindings: which services are needed (`router`, `brain`, `worker`, `commerce`, `shield`, `zero`)
- router integration: graphs, tools, BiDi/remote mode, prompt assets, model policy, fallback policy, tracing policy
- commerce overlay: supplier configs, metadata/taxonomy assets, connector declarations, sync directions
- pipelines/workflows: schedule, worker queues, infra targets
- observability and secret references
- compatibility outputs: `.env.example`, `mise` tasks, generated plugin/registration bundles, projected harvester configs

### 3. BiDi federated execution is first-class

It is particularly important to establish: the key execution boundary for project-owned code runs through `Router graph -> ToolExecutorStream -> project process`.

This means:

- `Router` decides what to execute at the graph/tool orchestration level;
- project executes its own code, SQL, API calls or local adapters in its own trust boundary;
- secrets, DSN, project-side credentials, and domain execution logic must not migrate to `ContextUnity` services;
- `BiDi federated execution` is not an optional detail, but one of the central reasons why the contract must be a platform/project split instead of pure embedding.

For the contract this means a separate mandatory semantic area:

- which tools are executed via Router locally/internally;
- which tools are federated and require `ToolExecutorStream`;
- which project-side executor is responsible for each tool group;
- which graph templates rely on federated execution;
- what runtime prerequisites are needed so that the graph can safely delegate execution back to the project.

### 4. Worker is capability-based, not mandatory

`Worker` should not artificially bloat the contract if the project doesn't actively use it yet.

Therefore, in the canonical contract, the `worker` section must be capability-based:

- `disabled`
  - project doesn't use Worker at all;
- `trigger-only`
  - project uses `StartWorkflow` / `GetTaskStatus` for durable background jobs;
- `durable-orchestrator`
  - project describes workflow bindings, schedules, task queues, retry/timeout policy;
- `future-sandbox`
  - reserved for later Worker-hosted code execution or compute isolation, only after runtime support is truly production-ready.

At the current moment, the real code shows:

- `StartWorkflow` and `GetTaskStatus` are already a real contract surface;
- `ExecuteCode` in `Worker` exists in proto/service, but is not yet a mature production contract;
- therefore the manifest must not make `ExecuteCode` a central use case until it's genuinely completed.

### 3. What the manifest must not do

- do not duplicate internal runtime semantics of `Router` and `ContextCore`;
- do not become a new transport contract;
- do not describe project business logic in the style of generated platform code;
- do not force platform services to import project Python modules directly.

### Responsibility Split

- `ContextCore`
  - owns canonical public runtime contracts, versioning, permission semantics, tenant identity rules, discovery and registry primitives;
  - if needed, owns only the pure data model for project manifest, not compiler/deployment logic.
- `ContextWorkshop`
  - owns higher-level compiler/validator (env projections, operator tasks, interactive Studio)
  - acts as an optional authoring layer, not runtime authority.
  - **Note:** Initial `ArtifactGenerator` lives in **`ContextCore.manifest.generators`** (not Workshop)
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



The logic is as follows:

- platform runtime lives in `ContextCore` + services;
- `contextunity.project.yaml` describes integration intent, but does not replace runtime contracts;
- `workshop` compiles the manifest into payloads/config/artifacts for the already existing platform contract;
- until the contract is canonical, any new file becomes just another source of truth;
- therefore, we must first fix the runtime boundary, schema, and projection model;
- only then migrate services to consume generated artifacts;
- only after that migrate the projects one by one.

## Canonical Project Contract Shape

The main focus now is not on a full pipeline factory, but on one universal contract for connecting a project repo to `ContextUnity`.

### Sections

- `project`
  - `id`, `name`, `tenant`, `profile`, `runtime_mode`
- `services`
  - which shared services the project consumes: `router`, `brain`, `worker`, `commerce`, `shield`, `zero`
- `router`
  - `graph_template` or allowed graph mode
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

After normalization, this contract should generate only understandable artifacts via projections:

- `router registration bundle`
- `tool executor bootstrap config`
- `bidi federated execution bootstrap config`
- `commerce overlay bundle`
- `worker schedule/workflow bindings`
- `.env.example` / operator config fragments
- `mise` / CLI task projections
- docs-facing integration summary

### Validation test

The contract is considered correct if:

- a standalone project can be described without handwritten startup payload;
- a remote project can be described such that BiDi execution leaves SQL/DB logic inside the project boundary;
- a commerce-overlay can be described without path hacks and project-root imports in `ContextCommerce`;
- the `Worker` section does not require inventing workflows for a project that doesn't actually use them yet;
- legacy embedded patterns can be described via target-state manifests plus separate migration overlays without legitimizing legacy manifest modes;
- new project onboarding is explained via this YAML without a "special recipe".

### Draft `contextunity.project.yaml`

Below is not the final standard, but a working draft of the schema taxonomy, close enough to what needs to be formalized in `ContextCore`/`Workshop`.

```yaml
apiVersion: contextunity/v1alpha4
kind: ContextUnityProject

project:
  id: contextmed
  name: ContextMed Analytics
  tenant: contextmed

services:
  router: { enabled: true }
  brain: { enabled: true }
  shield: { enabled: true }
  zero: { enabled: true }

router:
  default_graph: main
  graph:
    main:
      template: sql_analytics
      nodes:
      - name: planner
        type: llm
        model: openai/gpt-5-mini
        model_secret_ref: CU_ROUTER_PLANNER_MODEL_KEY
        prompt_ref: "src/chat/prompts.py::PLANNER_PROMPT"
        pii_masking: true

      - name: tool_execution
        type: federated
        tool_binding: execute_medical_sql

      - name: verifier
        type: llm
        model: inception/mercury-2
        model_secret_ref: CU_ROUTER_VERIFIER_MODEL_KEY
        prompt_ref: "src/chat/prompts.py::VERIFIER_PROMPT"
        pii_masking: true

      - name: visualizer
        type: llm
        model: inception/mercury-2
        model_secret_ref: CU_ROUTER_VISUALIZER_MODEL_KEY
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
      executor_id: contextmed-db-executor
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

Each LLM node specifies its own `model` and `model_secret_ref`. The project's `.env` holds the corresponding API keys. At manifest compilation time, `ArtifactGenerator` (which lives in `ContextCore.manifest.generators`, not Router) resolves `model_secret_ref` values from the **project's** `os.environ`. The SDK bootstrap then handles secret delivery based on Shield availability.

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
  default_graph: main
  graph:
    main:
      nodes:
        - name: planner
        type: llm
        model: openai/gpt-5-mini
        model_secret_ref: CU_ROUTER_PLANNER_MODEL_KEY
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
  - env variable name that holds the API key for this model (e.g., `CU_ROUTER_PLANNER_MODEL_KEY`)

Avoid using `_key` in the `model` field itself, because `_key` is too easily confused with API key naming.

### How API keys flow

1. Project's `.env` contains the API keys (sourced from `gopass`, GitHub Secrets, or similar).
2. At bootstrap, `ArtifactGenerator` (in `ContextCore.manifest.generators`) resolves each node's `model_secret_ref` from the project's `os.environ`, mapping provider → secret value.
3. SDK bootstrap extracts resolved secrets from the bundle.
4. **Shield available (production):** SDK calls `PutSecret` to Shield directly: `{tenant}/api_keys/{provider}` = value. Bundle sent to Router WITHOUT secrets.
5. **Shield unavailable (dev/staging):** SDK includes secrets inline in the bundle. Router stores them per-tenant in memory (`_project_secrets`). At LLM call time, `create_llm(tenant_id=...)` falls back to `_project_secrets` when Shield lookup fails.
6. **Single-tenant (Router owns keys):** Router uses its own env (`config.openai.api_key`). `model_secret_ref` not needed.
7. The manifest YAML stores only references (`model_secret_ref`), never raw API key values.

> **Future change:** When Shield proxy for LLM API keys is fully operational,
> `model_secret_ref` resolution may shift from `os.environ` to Shield `PutSecret` /
> `GetSecret` calls exclusively. The manifest field stays the same — only the
> SDK resolution backend changes. See [Security Plan](file:///home/oleksii/Projects/contextunity/plans/security_asymmetric_isolation.plan.md) AD-10.

Key architectural principle: `ArtifactGenerator` runs **project-side** (in the project's process via `ContextCore` SDK), not Router-side. This ensures:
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
    executor_id: "contextmed-db-executor"
    entrypoint: "chat.tools.MedicalSQLTool"
    config:
      read_only: true
      max_rows: 500
```

Rules:

- if `execution: federated`, then `executor_id` is required (validated by model)
- secret-bearing tools should default to `federated`, not `router-local`
- DSN and credentials stay in the project process — Router sends requests via BiDi stream

### SDK Bootstrap (`ContextCore.sdk.bootstrap`)

`register_and_start()` is the canonical project integration point.
One call handles manifest compilation, Router registration, secret sync,
and BiDi stream executor:

```python
from ContextCore.sdk.bootstrap import register_and_start

register_and_start(
    manifest_path="contextunity.project.yaml",
    router_url=settings.CU_ROUTER_URL,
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
from ContextCore.sdk import FederatedToolCallContext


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

#### Remote Router archetypes

- target `archetype: remote-router`
- `router.tools[*].execution = federated`
- `router.policy.ai_model_policy.role_bindings` defined
- `worker.mode = disabled`

#### Commerce Overlay archetypes

- target `archetype: commerce-overlay`
- `router` present for matcher/gardener flows
- `commerce` heavy config for vendors/suppliers
- `worker.mode = trigger-only` or `durable-orchestrator` depending on adopted background jobs

#### Embedded Router targets (Transitioning to Remote)

- target `archetype: remote-router`
- target `runtime_mode: service-integrated`
- migration overlay captures the current embedded-router legacy state
- target state removes direct in-process Router coupling from the production contract

### Schema design rules

- all secrets are references, never values
- runtime semantics must be referenced, not duplicated
- every optional service section must be omittable
- every generated artifact must be derivable from one manifest
- legacy modes must be explicit and time-bounded, not hidden defaults
- all `ai_model` values must be provider-qualified Router identifiers
- model identifiers and API key references must use different names and semantics

## Target Schema vs Migration Overlay

To avoid mixing the static platform contract with temporary migration context, the model must be split into two levels.

### 1. Target Schema

This is what must be established in `ContextUnity` as a canonical contract.

It describes:

- how a new project connects to the platform;
- which service sections are officially supported;
- which fields are considered normal for production;
- which generated artifacts are canonical outputs.

The target schema must not contain project-specific historical debt.

### 2. Migration Overlay

This is needed only for migrating existing projects from `as-is` to `target-state`.

It describes:

- legacy integration shape;
- compatibility flags;
- manual migration steps;
- temporary bridge modes.

The Migration overlay is not part of the long-term `ContextUnity` runtime contract.
Its place:

- in this master-plan;
- in the migration docs for specific projects;
- in the future, possibly in the `Workshop migration mode`, but not in the canonical production schema.

### Consequence for schema design

Thus:

- `ContextUnity` locks in the `Target Schema`;
- migration metadata exists separately as a `Migration Overlay`;
- legacy values must not become normal enum values in the stable schema version.

## Normative Target-State Contract

Everything below up to the `Migration Overlay` section is the normative target-state contract for the stable `ContextUnity` integration model.

## `v1alpha Target Schema` Spec

This section is the first compact stable schema artifact for `ContextUnity`.
Its purpose: to provide one coherent form of `contextunity.project.yaml` that can be further formalized in code, validators, and generators.

### Purpose

`v1alpha Target Schema` describes:

- how a project connects to `ContextUnity`;
- which service sections are officially supported;
- versioning strategy (`v1alpha` allows breaking changes, `v1beta` - additive only, `v1` - stable contract);
- how graph/tools/federated execution/model policy are specified;
- how `Worker` is described without artificial complication;
- which generated artifacts are canonical outputs.

### Non-goals

This schema does NOT describe:

- migration-only historical debt;
- raw secret values;
- internal Router runtime implementation details;
- project business logic implementation;
- project-local filesystem paths as part of the platform API.

### Top-level object

```yaml
apiVersion: contextunity/v1alpha4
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

Security signing env vars (`CU_PROJECT_SECRET` or `CU_SHIELD_GRPC_URL`)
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

Everything below until the `BiDi Federated Execution` section describes only migration semantics for existing projects and does not extend the stable manifest contract.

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
apiVersion: contextunity/v1alpha4
kind: ContextUnityMigrationOverlay

target_ref: contextunity.project.yaml

project:
  id: contextmed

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
#   - CU_ROUTER_URL → CU_ROUTER_GRPC_URL (canonical)
# This overlay can now be deleted — CONTEXTMED is fully manifest-driven.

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

#### Project A (Remote Router)

- `as_is.integration_style: startup-registration`
- `as_is.tool_execution: bidi-federated`
- `as_is.model_config_style: env-per-node`
- primary gaps:
  - startup registration in app startup
  - env-based node model overrides need normalization into `ai_model_policy`

#### Project B (Commerce Overlay)

- `as_is.integration_style: commerce-overlay`
- `as_is.tool_execution: mixed`
- `as_is.worker_usage: trigger-only`
- `as_is.model_config_style: env-per-role`
- primary gaps:
  - commerce overlays and sync flows need stable manifest projections
  - model/task settings need normalization into one Router policy surface

#### Project C (Service Import)

- `as_is.integration_style: service-import`
- `as_is.graph_embedding: package-import`
- primary gaps:
  - direct imports from `ContextRouter` internals violate service boundary
  - project must move to remote Router contract and generated registration artifacts

#### Project D (Embedded Router)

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

Everything below until the `Reference Manifests` section is once again normative contract material, but at the level of specific runtime boundaries rather than migration metadata.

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
      - executor_id: contextmed-sql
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

- `contextmed`-style SQL execution is representable without startup-time ad hoc registration logic;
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

Below, 4 reference manifests are needed not as final production files, but as a test that the schema genuinely covers live integrations.

### 1. Remote Router reference manifest

```yaml
apiVersion: contextunity/v1alpha4
kind: ContextUnityProject

project:
  id: project-a
  name: Project A
  tenant: project-a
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
  default_graph: main
  graph:
    main:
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
      - executor_id: project-a-sql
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

What it verifies:

- `RegisterTools` + graph template + BiDi SQL can be entirely described without handwritten bootstrap;
- `Worker` can genuinely be absent without artificial sections;
- project-side execution remains inside the project boundary.

### 2. Commerce Overlay reference manifest

```yaml
apiVersion: contextunity/v1alpha4
kind: ContextUnityProject

project:
  id: project-b
  name: Project B
  tenant: project-b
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
  default_graph: main
  graph:
    main:
      template: gardener
      config_ref: router/gardener.yaml

  tools:
    - name: project_b_matcher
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
  # NOTE: project-b does NOT use Worker/Temporal initially.
  # trigger-only is an aspirational future state; current state is disabled.

integration:
  registration:
    mode: generated_bundle
  env:
    output: build/.env.example
  tasks:
    output: build/mise.tasks.toml
```

What it verifies:

- `commerce` can genuinely be described as an overlay/adapters model rather than via `PROJECT_DIR`/`sys.path`;
- `Worker` for this archetype naturally begins with `trigger-only`, rather than requiring a complex orchestration schema right away;
- project connectors remain in the project repo, but become manifest-addressable.

### 3. Durable Orchestrator reference manifest

```yaml
apiVersion: contextunity/v1alpha4
kind: ContextUnityProject

project:
  id: project-c
  name: Project C
  tenant: project-c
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
  default_graph: main
  graph:
    main:
      template: news_engine
      config_ref: router/news_engine.yaml

  policy:
    ai_model_policy_ref: router/ai_models.yaml
    prompts_ref: router/prompts/

worker:
  mode: durable-orchestrator
  # NOTE: project-c uses ContextWorker gRPC service.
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

What it verifies:

- `project-c` already makes sense as a `Worker`-heavy project;
- even a project with historically embedded-origins must have a target-state manifest exclusively in canonical remote form.

### 4. Simple Remote Assistant reference manifest

```yaml
apiVersion: contextunity/v1alpha4
kind: ContextUnityProject

project:
  id: project-d
  name: Project D
  tenant: project-d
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
  default_graph: main
  graph:
    main:
      template: tagrai_assistant
      config_ref: router/tagrai.yaml

  policy:
    ai_model_policy_ref: router/ai_models.yaml
    prompts_ref: router/prompts/

worker:
  mode: disabled
```

What it verifies:

- even for the oldest project, the manifest must describe only the target general contract;
- there is no need to invent `Worker` usage where it does not actually exist.

## What These Reference Manifests Prove

If all 4 examples fit into a single schema, this means:

- the contract is already broad enough to cover real projects;
- the contract is already strict enough to separate canonical modes from legacy modes;
- `BiDi federated execution` and `Worker` do not remain "add-ons", but become explicit parts of the model;
- `Workshop` will visually assemble precisely these states in the future, rather than inventing new architecture on top of them.

## Schema Checklist

The checklist below is needed for quick manifest validation without reading the entire plan.

### Scope of this checklist

This checklist describes specifically the `Target Schema`.
Migration exceptions must be treated as overlay rules, not as part of the permanent contract.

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

Below is not simply "what is", but a clear path `as-is -> target-state`.

### `contextmed`

`as-is`

- the project registers tools and graph via startup/bootstrap code;
- SQL is executed via BiDi stream in the project process;
- the Worker is fundamentally not an important integration surface;
- the contract is already close to canonical, but resides in handwritten code.

`target-state`

- `remote-router`
- `service-integrated`
- generated Router registration bundle
- generated BiDi executor bootstrap config
- explicit prompt/model/tracing bindings in manifest
- `worker.mode = disabled`

`migration path`

1. Extract the current registration payload into manifest fields.
2. Generate registration bundle instead of handwritten bootstrap payload.
3. Generate BiDi stream bootstrap config for `execute_medical_sql`.
4. Keep project-side SQL execution within the project process boundary.
5. Remove startup-specific knowledge of Router from the Django app lifecycle.

### `traverse`

`as-is`

- the project relies heavily on `ContextCommerce` due to env/path coupling;
- project-specific connectors live in the project repo, but the platform expects them via path hacks;
- Worker is used fragmentarily and not as the primary contract surface;
- part of the flows are essentially background-oriented, but not formalized as a pure Worker contract.

`target-state`

- `commerce-overlay`
- `service-integrated`
- generated commerce overlay bundle
- project connectors declared explicitly in manifest
- `worker.mode = trigger-only` initially
- optional later move to `durable-orchestrator`

`migration path`

1. Move project overlays, suppliers, and connectors into the `commerce` section.
2. Replace `PROJECT_DIR` / `HARVESTER_CONFIG_DIR` / direct project imports with generated overlay artifacts.
3. Describe background tasks as explicit Worker triggers, rather than hidden side effects.
4. Normalize what is executed project-side and what goes through the Worker.
5. Only after stabilization, translate a portion of the flows into `durable-orchestrator`, if truly needed.

### `pinkpony`

`as-is`

- the project uses embedded Router style;
- the Worker is logically more important than in `contextmed` or `tagrai`;
- the integration boundary between project and Router is currently not purely service-based.

`target-state`

- `remote-router`
- `service-integrated`
- `worker.mode = durable-orchestrator`
- Router usage via canonical service contract

`migration path`

1. Explicitly describe the current embedded state in the migration overlay, not in the stable manifest.
2. Separate what is Worker-owned orchestration versus Router-owned reasoning/runtime.
3. Finalize news workflows, queues, and schedules in `worker`.
4. Transition Router coupling out of in-process mode into a generated integration contract.
5. Complete the migration to `service-integrated` and remove embedded Router dependence from the production contract.

### `tagrai`

`as-is`

- project acts as a transport host for embedded Router behavior;
- host app settings leak into Router internals;
- Worker is not a significant part of integration right now.

`target-state`

- `remote-router`
- `service-integrated`
- generated service bindings instead of direct config pass-through
- `worker.mode = disabled`

`migration path`

1. Explicitly describe the legacy host pattern in the migration overlay.
2. Establish host/router coupling as migration debt, not a feature.
3. Generate Router-facing integration artifacts instead of env/TOML pass-through.
4. Remove direct Router package embedding from the host app.
5. Transition the project to the canonical platform contract without a separate tagrai-specific boot path.

## How To Read “As-Is” And “How It Should Be”

For each project, the model must be read like this:

- `target-state manifest`
  - canonical intended shape
- `migration overlay`
  - current integration shape, temporary bridges, discrete migration steps

This is important so the stable manifest remains a pure deployment/runtime contract, and the migration logic exists separately and can disappear once the transition is complete.

## Next Steps 1-6

Below is an implementation-ready execution order for core coding and sequential migration of project integrations.

### 1. Implement `ContextUnityProject` core schema

Goal:

- code `ContextUnityProject` as a typed schema model;
- add validation rules for the stable target-state contract.

Result:

- schema model
- manifest parser
- validator
- canonical examples that pass validation
- rejection rules for migration-only fields inside stable manifest

Important:

- target-state only;
- without legacy migration fields inside the stable schema.

### 2. Implement `Migration Overlay` model

Goal:

- code a separate model/schema for migration overlays;
- make legacy/project-specific migration semantics formally validated, but isolated from the stable manifest.

Result:

- overlay model
- overlay validator
- explicit references from overlay to target manifest
- validation for `legacy_bridges`, `gaps`, `migration_path`, `acceptance`

Important:

- overlay optional;
- overlay project-specific;
- the overlay must disappear once the target-state is achieved.

### 3. Implement projection layer for generated artifacts

Goal:

- transform validated manifest models into runtime-facing generated artifacts;
- remove handwritten bootstrap payloads as the primary integration mechanism.

Result:

- `router registration bundle`
- `bidi federated execution bootstrap config`
- `commerce overlay bundle`
- `worker schedule/workflow bindings`
- `.env.example` / operator config fragments

Important:

- generator outputs must be derivable only from validated models;
- generated artifacts must not reintroduce project-path coupling.

### 4. Implement `Router extension unification`

Goal:

- unify `RegisterTools`, plugin manifests, dev overrides, and generated registration bundles into one implementation contract;
- eliminate competition between multiple ways of connecting project integrations.

Result:

- one production integration path for external projects
- compiled plugin/registration artifacts from manifest
- clear dev-only override story
- explicit mapping from manifest sections to Router runtime registration surfaces

Important:

- production path must be singular and explicit;
- embedding/override paths must be marked dev-only or migration-only.

### 5. Pilot migration: `contextmed` then `traverse`

Goal:

- verify in code that the schema + generators actually work on the two most important archetypes;
- first seal the clean remote Router case, then the Commerce-heavy overlay case.

Result:

- `contextmed` target manifest + overlay + generated registration/BiDi artifacts
- `traverse` target manifest + overlay + generated commerce/worker artifacts
- concrete remediation backlog for platform leakage discovered during migration

Important:

- `contextmed` validates Router/BiDi path first;
- `traverse` validates Commerce/Worker/project-overlay path second.

### 6. Pilot migration: `pinkpony` then `tagrai`, then refresh `Workshop`

Goal:

- deal with the two hardest legacy migrations after stabilizing platform tooling;
- only after this return to `Workshop` as a derived integration product.

Result:

- `pinkpony` target manifest + overlay + Worker-heavy migration path
- `tagrai` target manifest + overlay + removal of embedded Router host coupling
- `Workshop` as Integration Studio over already-working manifest/overlay/generator stack

Important:

- `Workshop` must stay downstream from runtime contract and generators;
- no `Workshop` refresh before platform and project pilots are proven.

## Recommended Immediate Order

The immediate working task sequence is as follows:

1. `ContextUnityProject` core schema
2. `Migration Overlay` model
3. artifact projections/generators
4. Router extension unification
5. `contextmed` -> `traverse`
6. `pinkpony` -> `tagrai` -> `Workshop`

## Conflicting Plans Folded Into Unity Track

To stop older integration directions from competing with the canonical manifest, the following active plans are now intentionally grouped under `plans/_system/_in_progress` as reconciliation inputs:

- `plans/_system/_in_progress/high_deployment_orchestration.md`
- `plans/_system/_in_progress/high_federated_tool_execution.md`
- `plans/_system/_in_progress/high_idempotent_deploy_lxc_vps.md`
- `plans/_system/_in_progress/high_plugin_architecture.md`
- `plans/_system/_in_progress/cli_backends_integration.md`
- `plans/router/high_runtime_dispatcher_and_sandboxes.md` should join this group next
- `plans/_system/service-mesh-plan.md` should join this group next

`done` plans that still describe startup registration, handwritten project bootstrap, or project-specific integration flows remain as historical context only and must not be treated as the target onboarding contract.

The following plans can remain in place, but must be treated as manifest-dependent, not canonical integration sources:

- `plans/workshop/high_pipeline_factory_and_compiler.md`
- `plans/view/high_autonomous_control_panel.md`
- `plans/_system/high_contextdocs_mcp_server.md`
- `plans/shield/mid_grpc_tls_implementation.md`

## Sequential Migration Strategy & Execution Plan

Below is the technical description of migration phase contents, complexity estimates, and the testing strategy.

### Cross-Plan Dependencies

| This plan's phase | Depends on (Security plan) | Nature |
|---|---|---|
| Phase 5: CONTEXTMED pilot | Security Phases 1-3 (core + SDK + Router) | CONTEXTMED needs `CU_PROJECT_SECRET` or session tokens before bootstrap works |
| Phase 5: CONTEXTMED pilot | Security Phase 4 (interceptor) | Per-project verification must be in place for pilot |
| Phase 6: PinkPony/Tagrai | Security Phase 7 (project migration) | Same `.env` and Ansible files touched |

| This plan's phase | Depends on (Authorization plan) | Nature |
|---|---|---|
| Phase 1-4: Schema + generators + Router unification | Authorization Phases 1-3 | Manifest authz surface and generated bundles must match the canonical authorization engine |
| Phase 5: CONTEXTMED pilot | Authorization Phase 4 | CONTEXTMED pilot must validate derived tool permissions, tenant binding and verified auth context |
| Phase 6: PinkPony/Tagrai | Authorization Phase 5 | Project manifest/overlay migration must move together with authz migration and runtime cleanup |

**Execution order:** Security Phases 1-4 + Authorization Phases 1-3 → This plan Phase 5 → Security Phase 7 + Authorization Phase 5 + This plan Phase 6

### Fundamental Execution Rules

1. **Test-Driven Schema Design:** Before writing service logic, `rejection tests` must be written that fail invalid manifests.
2. **Double-Run Safety:** In the service switchover phase, generating new bundles must happen in parallel with the old registration mechanism. Destroying the old mechanism happens only after a green pipeline on CONTEXTMED.
3. **Strict Sequencing:** Phase 6 (PinkPony and Tagrai) **CANNOT** begin until full closure of Phase 5 and reaching parity regarding ContextWorker (specifically gRPC schedules).

### Critical Dependencies

- **ContextWorker Parity** (Blocks Phase 6 — *PinkPony*): Before PinkPony migrates, the `ContextWorker` gRPC API must support creating schedules, retry-policies, and worker management.
- **Commerce BiDi Tools Definition** (Blocks generators in Phase 3): The Commerce platform must be fully analyzed and described in the `group: commerce-matcher` format so the generator knows how to pass 15+ existing tools as `federated / router-local`.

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
| 5: CONTEXTMED + Traverse | M (Medium) | Pending | E2E BiDi, commerce overlay verification |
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
- **CONTEXTMED:** SQL query from Chat UI works via generated BiDi bootstrap (not hardcoded `chat/apps.py`). Verify `executor_id: contextmed-sql` in Router logs.
- **Traverse:** `sync_products.py` accesses commerce via generated overlay bundle (not `PROJECT_DIR`). Harvester finds taxonomy overlays.

#### Phase 6 Testing: Migration & Boundary
- **PinkPony:** grep-test: zero `from ContextRouter.modules.*` / `from temporalio` imports. Worker parity: gRPC `StartWorkflow` = direct client behavior.
- **Tagrai:** app loads without env override injection into Router internals. Everything via generated registration bundle.
- **Workshop UI:** import `contextunity.project.yaml` and visualize state.

### Completion Log

- **Phase 1**: ✅ `ContextUnityProject` Pydantic models with exhaustive negative rejection tests integrated into `packages/core`.
- **Phase 2**: ✅ `ContextUnityMigrationOverlay` model with dependency coverage checks (legacy bridges vs gaps vs blocking) integrated into `packages/core`.
- **Phase 3**: ✅ Initial `ArtifactGenerator` implemented in `packages/core/src/ContextCore/manifest/generators.py`. Transforms `contextmed` test payload into Router Registration, BiDi Bootstrap, and Worker Bindings. Note: lives in Core (not Router/Workshop) because SDK-side compilation runs in project process.
- **Phase 4**: ✅ Dynamic Push Architecture via `RegisterManifest` gRPC RPC. Manifest Idempotency (Hash Deduplication in Redis) and strict 3-Layer Tenant Isolation.

**Highest-risk remaining items:** 
1. **Traverse commerce overlay:** CONTEXTMED pilot is low-risk (proven end-to-end). 
   Traverse requires `generate_commerce_overlay_bundle()`. **Missing spec:** 
   The generator must output `commerce_overlay.json` containing: 
   `{"harvester_config_dir": "...", "taxonomy_overlays": [...], "brand_seed": [...]}`. 
   Recommend: Write Traverse reference manifest and overlay spec BEFORE Phase 5.
2. **Race condition on startup:** Concurrent `ContextRouter` instances may trigger
   concurrent `PutSecret` calls to Shield. Shield's `project_secrets` table MUST 
   have UPSERT semantics (`ON CONFLICT (project_id, provider) DO UPDATE`).

---

## Phase 1: Define The Canonical Contract

Goal: Lock in the `ContextUnityProject` schema before any runtime migration.

Process and describe in the plan/spec:

- manifest fields for the 4 integration types that already exist in the code:
  - remote Router project (`contextmed`)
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

Separately in this phase, you must record:

- which graph/tool scenarios are `federated by design`;
- how the manifest describes the project-side executor and stream lifecycle;
- how the manifest describes `Worker` in cases of `unused`, `trigger-only`, `durable-orchestrator`.

Reference sources:

- [plans/workshop/high_pipeline_factory_and_compiler.md](/home/oleksii/Projects/contextunity/plans/workshop/high_pipeline_factory_and_compiler.md)
- [plans/_system/_in_progress/high_plugin_architecture.md](/home/oleksii/Projects/contextunity/plans/_system/_in_progress/high_plugin_architecture.md)
- [docs/projects.md](/home/oleksii/Projects/contextunity/docs/projects.md)

## Phase 2: Normalize Router Extension Story

Goal: Unify `plugin.yaml`, `RegisterTools`, `override_path` and direct embedding into a coherent model.

Decision in the plan:

- define a single production path for external project integration;
- separate dev-only embedding/override mode from production runtime contracts;
- align when `plugin.yaml` is generated vs when the registration bundle is generated;
- shift the plugin loading model from "yet another connection path" to "compiled artifact of project manifest".

A separate condition for this phase:

- `BiDi federated execution` must be treated as the primary execution model for project-owned tools, not as an incidental transport detail.

Key files:

- [services/router/src/ContextRouter/core/plugins.py](/home/oleksii/Projects/contextunity/services/router/src/ContextRouter/core/plugins.py)
- [services/router/src/ContextRouter/core/registry.py](/home/oleksii/Projects/contextunity/services/router/src/ContextRouter/core/registry.py)
- [services/router/src/ContextRouter/cli/app.py](/home/oleksii/Projects/contextunity/services/router/src/ContextRouter/cli/app.py)

## Phase 3: Remove Platform Leakage From Service Contracts

Goal: Eliminate project defaults and path-based coupling from shared services.

Need to separately elaborate in the plan:

- tenant identity only from validated runtime context/token;
- prohibition of project-specific defaults in shared services;
- replacing env/path hooks with typed artifact loading;
- moving registration/secrets sync out of startup side effects into an explicit integration lifecycle.

Also:

- remove implicit assumptions that project code executes inside `ContextUnity`;
- establish that project-owned execution goes either through the BiDi executor or through an explicitly described Worker binding, but not via path imports into shared services.

Key files:

- [packages/commerce/src/pim/apps.py](/home/oleksii/Projects/contextunity/packages/commerce/src/pim/apps.py)
- [packages/commerce/src/harvester/registry.py](/home/oleksii/Projects/contextunity/packages/commerce/src/harvester/registry.py)
- [packages/commerce/src/pim/views/products/attributes.py](/home/oleksii/Projects/contextunity/packages/commerce/src/pim/views/products/attributes.py)
- [packages/core/src/ContextCore/sdk/router_client.py](/home/oleksii/Projects/contextunity/packages/core/src/ContextCore/sdk/router_client.py)

## Phase 4: Migrate Existing Projects In A Safe Order

### 4.1 `contextmed` First

Why first:

- the cleanest remote integration contract;
- one graph template, one BiDi SQL tool, understandable tenant/security model;
- least commerce/path coupling.

What the migration should yield:

- a manifest that completely reproduces the current registration payload;
- generated registration artifact instead of handwritten bootstrap;
- formalized BiDi executor contract for `execute_medical_sql`;
- formalized prompt/model/shield bindings.

Reference files:

- [src/chat/apps.py](/home/oleksii/Projects/cu-projects/contextmed/src/chat/apps.py)
- [src/chat/router_client.py](/home/oleksii/Projects/cu-projects/contextmed/src/chat/router_client.py)
- [docs/chat-architecture.md](/home/oleksii/Projects/cu-projects/contextmed/docs/chat-architecture.md)

### 4.2 `traverse` Second

> **MOVED:** The detailed migration overlay and extraction steps for Traverse have been moved to a dedicated active plan: `plans/_system/high_project_migration_overlay.md`. This was done to separate the static canonical architecture described in this document from the actively evolving migration tasks.

### 4.3 `pinkpony` Third

Why third:

- this is the first major counter-example: the project declares service usage, but actually imports the Router graph directly;
- it will help clearly delineate `embedded-brain dev mode` from `service-runtime mode`.

What the migration should yield:

- transitioning `pinkpony` to canonical service-based Router execution;
- formalized Worker/Temporal integration contract.

Reference files:

- [README.md](/home/oleksii/Projects/cu-projects/pinkpony/README.md)
- [.env.example](/home/oleksii/Projects/cu-projects/pinkpony/.env.example)
- [src/pinkpony/core/router.py](/home/oleksii/Projects/cu-projects/pinkpony/src/pinkpony/core/router.py)
- [src/pinkpony/config.py](/home/oleksii/Projects/cu-projects/pinkpony/src/pinkpony/config.py)

### 4.4 `tagrai` Fourth

> **MOVED:** The specific migration strategy and architectural decoupling requirements for Tagrai have been moved to `plans/_system/high_project_migration_overlay.md`.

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

After unifying the project connection contract, `Workshop` can be safely returned to its original idea of a separate online service.

### Updated concept

`ContextWorkshop` must become an `Integration Studio` rather than a generator of new architecture:

- visually configures the agent;
- connects the project, API, data source, service capability;
- validates compatibility against the platform contract;
- outputs a clear `contextunity.project.yaml` and derived integration artifacts.

### Service modes

- `visual mode`
  - UI builder for graph/tool/service configuration
- `operator mode`
  - review, validation, diff, migration assistance
- `compiler mode`
  - export YAML + generated bundles
- `migration mode`
  - intake existing project and reconstruct probable manifest from current code/config

### Why this ordering matters

If `Workshop` is built earlier, it will start inventing its own integration model.
If the project contract is stabilized first, then `Workshop` will become a transparent UX layer on top of the already-canonical architecture.

### Workshop should eventually consume

- canonical schema from the project integration track;
- service capability descriptors from `ContextUnity`;
- federated execution descriptors for Router-to-project delegation;
- Worker capability descriptors and maturity levels;
- compatibility rules for legacy project archetypes;
- migration helpers for `contextmed`, `traverse`, `pinkpony`, `tagrai`.

### Workshop should eventually produce

- validated YAML contract;
- preview of generated Router/Commerce/Worker artifacts;
- operator-facing checklist for required secrets/env/runtime prerequisites;
- migration diff: `current project state -> target contract`.

## Acceptance Criteria

- one can explain the onboarding of a new project without referring to 5 different integration mechanisms;
- the runtime boundary between `ContextUnity` and the project repo is described as clearly as the manifest itself;
- tenant, tool registration, model policy, secrets, tasks, and service bindings are described in a single manifest without duplicating runtime semantics;
- `BiDi federated execution` is described as a first-class contract, rather than an incidental implementation detail;
- `Router`, `Commerce`, `Worker` no longer require project-specific hardcoded defaults;
- `ContextUnity` remains a reusable platform, rather than a collection of project-specific boot paths;
- `contextmed` and `traverse` are round-tripped through the manifest without losing their current behavior;
- `Worker` can be connected gradually and explicitly, without the requirement of populating artificial workflow sections for every project;
- `pinkpony` and `tagrai` have a clear migration path to a service-based runtime, while embedded-host/embedded-router remain merely migration debt, not a target contract;
- `Workshop` helps standardize integration, but does not substitute runtime contracts.

- `contextmed` and `traverse` workflows are abstracted away cleanly without handwritten references;
