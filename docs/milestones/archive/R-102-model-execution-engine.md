---
id: R-102
title: Unified Model Execution Engine, Model Pools, and Dynamic Strategies
doc_type: contract
status: completed
closure:
  status: completed
  closed_at: "2026-10-20T02:10:02+00:00"
  closed_commit: de89683ff1e916092c4530884abf088b3de256f3
owners:
- services/router/src/contextunity/router/modules/models/
- services/router/src/contextunity/router/cortex/compiler/platform_tools/
invariants:
- 'INV-NATIVE-CLASSIFIER-ARCHITECTURE: SubQ Snap is implemented as a native BaseClassifier (ModelType.CLASSIFIER) in services/router/src/contextunity/router/modules/models/classifier/subq.py following the proven JevClassifier / OpenAIDecisionClassifier architecture. Registered in BUILTIN_CLASSIFIERS under key subq/classifier.'
- 'INV-ROUTER-CONFIG-CREDENTIALS: SubQ credentials and settings are defined in RouterConfig.subq via SubQConfig (api_key, base_url, default_model) in services/router/src/contextunity/router/core/config/providers.py and wired to SUBQ_API_KEY / CU_ROUTER_SUBQ_API_KEY in main.py.'
- 'INV-BOUNDED-DECISIONS-TRANSPORT: SubQClassifier._post() sends bounded HTTPS POST to https://api.subq.ai/v1/systemone with Bearer token authentication, timeout, byte limits, and redacted credentials in traces, returning structured ClassifierResponse with token usage ($0.05/1M input tokens).'
- 'INV-TOOL-API-CAPACITY: The classify invocation declares max_choice_criteria in tool settings and Router forwards it to the selected classifier API invocation configuration. The API adapter raises ConfigurationError before HTTP when serialized criteria exceed that setting, counting reserved API choices such as __no_match__. Capacity is not imposed by Core, Commerce, or provider-global defaults.'
- 'INV-UNIFIED-MODEL-POOL-ENGINE: ModelPoolExecutor executes candidate models across all modalities (LLM, Classifier, Embedding) via declared strategies (fallback, first_win, parallel).'
- 'INV-FALLBACK-STRATEGY: strategy fallback performs sequential retry across candidates on retryable errors (429, 5xx, timeout, quota). Non-retryable errors fail immediately without retry. Returns a single result.'
- 'INV-FIRST-WIN-STRATEGY: strategy first_win races all candidates concurrently (asyncio.wait FIRST_COMPLETED), returns the first valid response, and cancels all remaining tasks. Returns a single result.'
- 'INV-PARALLEL-STRATEGY: strategy parallel invokes all candidates concurrently (asyncio.gather), returning a map of all model results ({model_name: result}) for consensus, voting, and auditing.'
- 'INV-PER-CANDIDATE-CREDENTIALS: Each candidate in a pool uses its declared secret_ref and settings (e.g. max_choice_criteria), isolating credentials across providers.'
- 'INV-TOOL-POOL-DISPATCH: platform:classify dispatches through ModelPoolExecutor with model scoping, enforcing fail-closed boundaries against unconfigured models.'
- 'INV-DYNAMIC-INSTRUCTIONS: platform:classify accepts dynamic caller instructions override, falling back to manifest tool defaults when omitted.'
- 'INV-PURGE-LEGACY-FALLBACK-ARTIFACTS: Retired LLM-only FallbackModel and broken StructuredOutputLLMClassifier in favor of the unified ModelPoolExecutor.'
- 'INV-TOOL-POOL-PRESERVATION: ExecuteTool and platform tool compilers MUST preserve declared model pools intact and dispatch through ModelPoolExecutor without collapsing pools into a single candidate.'
- 'INV-GATEWAY-NO-RETRY-LOOPS: ModelInvocationGateway contains no internal retry or classification candidate loops; all retry and fallback behavior delegates exclusively to RetryExecutor and ModelPoolExecutor.'
- 'INV-POOL-MODALITY-ENFORCEMENT: ModelPoolConfig.type is validated by compiler and runtime resolvers to guarantee candidate modality homogeneity fail-closed before provider I/O.'
- 'INV-FRONTIER-TIER-ISOLATION: Fallback chains and runtime candidate resolution are prohibited from escalating to tier: frontier models unless explicitly authorized in the pool manifest candidate list or caller override.'
- 'INV-VIRTUAL-POOL-COMPILATION: Standalone tools (router.tools.<tool_id>) with direct model bindings compile at ExecuteTool ingress into formal __virtual__/<tool_id> pools; virtual pools do not apply to internal Cortex graph nodes or transformers.'
depends_on:
- R-002
---

# Unified Model Execution Engine, Model Pools, and Dynamic Strategies

## Outcome and Purpose

Replace fragmented, modality-specific fallback wrappers (`FallbackModel` hardcoded to `BaseLLM`, `StructuredOutputLLMClassifier` throwing `ModelCapabilityError`) with a unified, modality-agnostic model pool execution engine.
Integrate discrete classifier providers (SubQ Snap, OpenAI Decisions) directly into the unified engine and `platform:classify`.

This milestone delivers:
1. Native `SubQClassifier` provider with per-invocation `max_choice_criteria` capacity checks.
2. `ModelPoolExecutor`: Generic pool execution engine supporting `strategy: fallback`, `strategy: first_win`, and `strategy: parallel`.
3. Per-candidate credential switching (`secret_ref`) and runtime settings (e.g., `max_choice_criteria`).
4. Integration of `platform:classify` with `ModelPoolExecutor` and support for caller instruction overrides.
5. Decomposed `ModelInvocationGateway` god-module into thin accounting gateway, `ModelPoolExecutor`, `RetryExecutor`, and `AgenticGuidanceInterceptor`.
6. Strict 3-level budget hierarchy with virtual pools for standalone models.
7. First-class integration of `ExecuteTool` into the Brain Durable Execution Trace pipeline with secondary OTLP telemetry forwarding.
8. Elimination of legacy broken fallback wrappers and rigid graph wrapping.

---

## Architecture: Model Execution & Gateway Decomposition

### 1. Problem Statement & Motivation
Historical versions of Router concentrated model invocation, retry loops, streaming state machines, budget checks, classification candidate failovers, and legacy observer mechanics inside a monolithic ~1,370-line class (`ModelInvocationGateway`). This violated the single-responsibility principle, tightly coupled model transport with orchestration logic, and created brittle tests.

Router decomposes model execution into decoupled, single-responsibility components:

```mermaid
flowchart TD
    Request["Client / Tool Execution Request"] --> Gateway["ModelInvocationGateway<br/>(Ingress Facade: Validation, Budget Reserve, Trace Finalization)"]
    Gateway --> Interceptor["AgenticGuidanceInterceptor<br/>(Injects Ethos driven strictly by InvocationOrigin)"]
    Interceptor --> PoolExecutor["ModelPoolExecutor<br/>(Resolves Pools, Virtual Pools & Strategies)"]
    PoolExecutor --> RetryExec["RetryExecutor<br/>(Exponential Backoff & Jittered Retries)"]
    RetryExec --> Transport["BaseModel Transport Attempt Boundary<br/>(SubQ, OpenAI, Anthropic, Vertex)"]
    Gateway -. Emits .-> Trace["Brain Execution Trace<br/>(TerminalTraceSnapshot)"]
```

### 2. Separation of Responsibilities

1. **`ModelInvocationGateway` (Ingress Facade & Accounting Boundary)**
   - **Scope**: Public entry point coordinating top-level request validation, atomic budget reservation, candidate pool execution, and terminal trace emission.
   - **Responsibilities**:
     - Preflight schema and token-budget validation before network I/O (`model.estimate_cost(request)`).
     - Atomic budget reservation against project and pool ceilings; post-attempt settlement.
     - PII sanitization and emission of `SafeModelTelemetryRecord` / `TerminalTraceSnapshot`.
     - Coordination of `ModelPoolExecutor`, returning unified result envelopes to callers.
   - **Non-Responsibilities**: No retry loops, no per-attempt socket transport, no streaming state accumulation.

2. **`BaseModel` Transport Attempt Boundary**
   - **Scope**: Single-attempt execution boundary for low-level provider model transport calls.
   - **Responsibilities**:
     - Driver network communication with provider API.
     - Encapsulated streaming state protocol (`StreamingStateMachine`).
     - Raw error translation into typed exceptions (`ModelRateLimitError`, `ModelTimeoutError`, `ModelError`).

2. **`ModelPoolExecutor` (Pool & Strategy Orchestrator)**
   - **Scope**: Evaluates model pool execution strategies across all modalities (LLM, Classifier, Embeddings).
   - **Responsibilities**:
   - Dispatches invocations according to the declared pool strategy (`fallback`, `first_win`, `parallel`).
     - Isolates credentials per candidate model via manifest `secret_ref`.
     - Validates runtime model overrides against admitted pool candidates (fail-closed).
   - Compiles standalone model references into single-candidate virtual pools (`strategy: fallback`).

3. **`RetryExecutor` (Backoff & Resiliency)**
   - **Scope**: Reusable retry policy engine.
   - **Responsibilities**:
     - Handles exponential backoff with full jitter for transient provider failures (HTTP 429, 5xx, timeouts).
     - Consults `model.is_retryable(error)` predicate to distinguish transient transport errors from fatal configuration/bad-request errors.
     - Enforces maximum attempt limits and timeout budgets.

4. **`AgenticGuidanceInterceptor` (Ethos Policy Injection)**
   - **Scope**: Interceptor enforcing `SYSTEM_INSTRUCTIONS_AGENTIC_ETHOS`.
   - **Responsibilities**:
     - Injects agentic guidance strictly when `ModelInvocationContext` signifies an agentic workflow (reasoning, planning, multi-step tool use).
     - Preserves clean system prompts for direct, low-latency, or discrete tools (e.g. discrete SKU classification or embedding generation).

5. **Streaming State Machine**
   - Encapsulated cleanly within model classes (`BaseLLM._stream` / streaming event generators yielding `ModelStreamEvent`) instead of gateway-level tracking.

6. **Elimination of Legacy Fallback Machinery**
   - Completely removes legacy `FallbackModel` (which was hardcoded to `BaseLLM`) and `StructuredOutputLLMClassifier`.
   - Eliminates `fallback_context.py` and old fallback-observer hooks in favor of native `BaseClassifier` providers (`SubQClassifier`, `OpenAIDecisionClassifier`) governed by `ModelPoolExecutor`.

---

## Tasks in This Milestone

### task: router-subq-classifier-provider

```yaml
task_ref: router-subq-classifier-provider
target: Implement SubQClassifier natively as BaseClassifier in Router models registry, following the JevClassifier pattern
contract_revision: 2
scope:
- services/router/src/contextunity/router/core/config/providers.py
- services/router/src/contextunity/router/core/config/main.py
- services/router/src/contextunity/router/modules/models/classifier/subq.py
- services/router/src/contextunity/router/modules/models/registry/types.py
- services/router/src/contextunity/router/modules/models/registry/main.py
- services/router/src/contextunity/router/modules/models/types.py
- services/router/tests/models/test_subq_classifier.py
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:router-subq-classifier-provider:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 2
  candidate_tree: b9ca2c526a0c4f917572dca0e5ef8fab5f74bd3b
  committed_oid: 2873e55272549caf2b116750cfc71b8e15ae4d83
  accepted_at: "2026-10-18T14:57:48.418510917+00:00"
```

#### Contract and Acceptance Criteria
- Implements `SubQClassifier(BaseClassifier)` in `services/router/src/contextunity/router/modules/models/classifier/subq.py`.
- Registered under `subq/classifier` in `BUILTIN_CLASSIFIERS` with `ModelType.CLASSIFIER`.
- Dispatches HTTP POST to `https://api.subq.ai/v1/systemone` using Bearer authentication from `SUBQ_API_KEY`.
- Produces typed `ClassifierResponse` with structured `ClassificationResult` and token usage ($0.05/1M input tokens).
- Fails closed with `AuthenticationError` if API key is missing, and redacts credentials in traces and logs.

---

### task: router-subq-classifier-capacity

```yaml
task_ref: router-subq-classifier-capacity
target: Pass per-invocation classify capacity to the selected API classifier and reject overflow before HTTP
contract_revision: 3
depends_on:
- router-subq-classifier-provider
invariants:
- 'INV-TOOL-API-CAPACITY: The classify invocation declares max_choice_criteria in tool settings and Router forwards it to the selected classifier API invocation configuration. The API adapter raises ConfigurationError before HTTP when serialized criteria exceed that setting, counting reserved API choices such as __no_match__. Capacity is not imposed by Core, Commerce, or provider-global defaults.'
scope:
- services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py
- services/router/src/contextunity/router/modules/models/classifier/subq.py
- services/router/tests/unit/cortex/test_classify.py
- services/router/tests/models/test_subq_classifier.py
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:router-subq-classifier-capacity:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 3
  candidate_tree: a8b7ade8d6a103aa34c2ac1bdde717a8df179303
  committed_oid: 63df80ac2b0f6680ff74729a96ccbbd0a46860c4
  accepted_at: "2026-10-18T15:12:17.865599208+00:00"
```

#### Contract and Acceptance Criteria
- `max_choice_criteria` is declared in tool settings and passed to the classifier adapter.
- The classifier adapter counts total options including reserved `__no_match__`.
- If criteria count exceeds `max_choice_criteria`, raises `ConfigurationError` preflight without network I/O.

---

### task: model-invocation-gateway-refactor

```yaml
task_ref: model-invocation-gateway-refactor
target: Refactor ModelInvocationGateway into an Ingress Facade coordinating validation, budget reservation, pool execution, and terminal telemetry
contract_revision: 2
depends_on:
- router-subq-classifier-capacity
scope:
- services/router/src/contextunity/router/modules/models/invocation_gateway.py
- services/router/src/contextunity/router/modules/models/base.py
- services/router/tests/models/test_base_classifier.py
- services/router/tests/models/test_providers.py
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:model-invocation-gateway-refactor:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 2
  candidate_tree: 398a0c290bdcb954a8e87a68c8fb034df0c617f9
  committed_oid: c68fd759ca80084d446b726ae06a989dd4a00e0d
  accepted_at: "2026-10-18T15:49:04.444567173+00:00"
```

#### Contract and Acceptance Criteria
- **Ingress Facade & Accounting Boundary**: `ModelInvocationGateway` serves as the public entry facade coordinating top-level request validation, atomic budget reservation, candidate pool execution via `ModelPoolExecutor`, and terminal trace emission.
- **Preflight Budget Check**: Before network I/O, invokes `model.estimate_cost(request)` and checks against the remaining active budget in the censor/recorder. If the estimated cost exceeds remaining budget, raises `ModelBudgetExceededError` fail-closed without network calls.
- **PII Sanitization & Telemetry**: Emits `SafeModelTelemetryRecord` with redacted headers, masked tokens, and sanitized payload previews to active run recorder.
- **Exception Normalization**: Maps raw provider network and transport errors into typed exceptions: `ModelRateLimitError`, `ModelTimeoutError`, `ModelAuthenticationError`, and `ModelError`.
- **Pure Async Streaming**: Delegates streaming to `model.stream(request)` returning an `AsyncIterator[ModelStreamEvent]` directly. Gateway does not maintain streaming buffer accumulators or chunk-stitching state.
- **BaseModel Transport Attempt Boundary**: Single attempt execution and provider socket I/O are owned by `BaseModel`, not the gateway.
- **Explicit Non-Goals & Removal**:
  - No retry loops (owned by `RetryExecutor`).
  - No pool candidate iteration or fallback loops (owned by `ModelPoolExecutor`).
  - No dynamic ethos prompt injection (owned by `AgenticGuidanceInterceptor`).
  - Completely deletes legacy `FallbackModel`, `StructuredOutputLLMClassifier`, `fallback_context.py`, and fallback-observer machinery once replaced.

---

### task: retry-executor

```yaml
task_ref: retry-executor
target: Implement standalone RetryExecutor with exponential backoff, jitter, and model-level error classification for candidate transport attempts
contract_revision: 2
depends_on:
- model-invocation-gateway-refactor
scope:
- services/router/src/contextunity/router/modules/models/retry_executor.py
- services/router/src/contextunity/router/modules/models/base.py
- services/router/tests/unit/models/test_retry_executor.py
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:retry-executor:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 2
  candidate_tree: 51aa27aa4da639023a7a0d6a25b6ce80cce9483e
  committed_oid: 348222daf104ef050463956a482eda2fc2be1b1b
  accepted_at: "2026-10-18T17:12:59.550262806+00:00"
```

#### Contract and Acceptance Criteria
- **Class Implementation**: `RetryExecutor` in `services/router/src/contextunity/router/modules/models/retry_executor.py`.
- **Input**: A candidate execution callable (invoking `BaseModel` transport attempt), `RetryPolicy`, and `BaseModel`.
- **Error Classification**: Distinguishes errors via `model.is_retryable(error)`:
  - *Retryable*: HTTP 429 (`ModelRateLimitError`), HTTP 5xx / provider outages (`ModelError` transient), network timeouts (`ModelTimeoutError`).
  - *Fatal (Non-retryable)*: HTTP 400 Bad Request, `ModelBudgetExceededError`, `ModelCapabilityError`, schema validation errors. Terminate immediately fail-closed without retrying.
- **Jittered Backoff**: Computes wait duration using exponential backoff with full jitter: `backoff = random.uniform(0, min(max_backoff_ms, initial_backoff_ms * (factor ** attempt)))`.
- **Termination**: Raises `ModelExhaustedError` if all attempts in `RetryPolicy.max_attempts` are exhausted with retryable errors.

---

### task: agentic-guidance-interceptor

```yaml
task_ref: agentic-guidance-interceptor
target: Implement AgenticGuidanceInterceptor to conditionally inject agentic ethos only for agentic workflows
contract_revision: 1
depends_on:
- model-invocation-gateway-refactor
scope:
- services/router/src/contextunity/router/modules/models/agentic_guidance.py
- services/router/tests/unit/models/test_agentic_guidance.py
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:agentic-guidance-interceptor:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 612516988cedece936ba4c724f0e274b39437c9b
  committed_oid: c90e7827022940a35b0b0b8615bc40e79ff537bd
  accepted_at: "2026-10-18T17:22:54.261761706+00:00"
```

#### Contract and Acceptance Criteria
- **Cryptographic Origin-Driven Ethos Injection**: Derives applicability strictly from the verified `InvocationOrigin` registry on `ModelInvocationContext.origin`:
  - *Agentic Workflows* (`GRAPH_LLM_NODE`, `COMPILED_AGENT`, `DISPATCHER_AGENT`): Injects signed system ethos instructions (`SYSTEM_INSTRUCTIONS_AGENTIC_ETHOS`) to guide reasoning, autonomy constraints, and tool usage.
  - *Discrete Tool Invocations* (`PLATFORM_CLASSIFY`, standalone tool execution): Passes caller instructions untouched without modifying prompts or appending ethos. Preserves signed origin registry integrity without reliance on unverified caller-controlled boolean flags.
- **Token Efficiency & Provenance**: Prevents prompt bloat and unnecessary overhead on latency-critical platform tool executions while maintaining immutable release provenance.

---

### task: unified-model-pool-executor

```yaml
task_ref: unified-model-pool-executor
target: Implement generic ModelPoolExecutor supporting fallback, first_win, parallel, and direct strategies across all BaseModel modalities with credential isolation
contract_revision: 3
depends_on:
- retry-executor
- agentic-guidance-interceptor
scope:
- services/router/src/contextunity/router/modules/models/pool_executor.py
- services/router/src/contextunity/router/modules/models/types.py
- services/router/tests/unit/models/test_pool_executor.py
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:unified-model-pool-executor:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 3
  candidate_tree: 73bf824862e86337a883db20ea8631bdf05adc2c
  committed_oid: 2baef14bdab1d3fd183253e3ae108c4c782cf95f
  accepted_at: "2026-10-18T17:40:57.990625572+00:00"
```

#### Contract and Acceptance Criteria
- **Modality Agnostic**: Executes candidate pools across all `BaseModel` types (`LLM`, `Classifier`, `Embedding`).
- **Strategy Implementations**:
  1. `strategy: fallback`: Iterates candidates sequentially. Executes candidate via `RetryExecutor`. If candidate exhausts retries on retryable errors or quota exhaustion, logs warning and proceeds to next candidate. Non-retryable errors stop immediately fail-closed. Returns single winning response.
  2. `strategy: first_win`: Dispatches all candidates concurrently via `asyncio.wait(..., return_when=FIRST_COMPLETED)`. First valid response is returned; all other pending tasks are cancelled immediately via `task.cancel()`.
  3. `strategy: parallel`: Concurrently executes all candidates via `asyncio.gather(..., return_exceptions=True)`. Returns structured dictionary `{candidate_name: result_or_error}` for consensus, multi-model comparison, and voting.
- **Per-Candidate Credential Isolation**: Resolves each candidate's credential using its declared `secret_ref`, ensuring zero cross-provider key leakage.
- **Runtime Model Scoping**: Caller overrides (`config={"model": "..."}`) are validated fail-closed against admitted candidates in the tool's pool. Unauthorized models raise `ConfigurationError`.
- **Virtual Pool Compilation**: Single model tools (declared via `model: <name>:<secret_ref>` without a pool) are compiled into an implicit virtual pool `__virtual__/<tool_id>` with `strategy: fallback` inheriting the C1 project budget ceiling.

---

### task: classifier-pool-dispatch

```yaml
task_ref: classifier-pool-dispatch
target: Connect platform:classify to ModelPoolExecutor with model scoping and 4-tier prompt resolution
contract_revision: 4
depends_on:
- unified-model-pool-executor
scope:
- services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py
- services/router/tests/unit/cortex/test_classify.py
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:classifier-pool-dispatch:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 4
  candidate_tree: a22984174d6f51606517f4348065cd26d6ad6be6
  committed_oid: ad824b2e85071f95acab480138c91105a5c7e4d2
  accepted_at: "2026-10-18T19:44:29.038894541+00:00"
```

#### Contract and Acceptance Criteria
- **Pool Dispatch**: `platform:classify` routes execution through `ModelPoolExecutor`.
- **Registered Runtime Configuration**: Pool and tool declarations flow through the accepted v1alpha10 manifest registration path into the active Router project graph. Classification tests cover the registered pool configuration and fail-closed model scoping.
- **4-Tier Prompt Resolution**:
  1. Dynamic caller instructions override (`request.instructions` / `config={"instructions": "..."}`).
  2. Tool manifest declaration (`router.tools.<tool_id>.instructions`).
  3. Candidate model declaration (`pool.models[i].settings.prompt`).
  4. Fail closed: raises `ConfigurationError("No instructions or prompt provided for tool invocation")`.
- **No Agentic Ethos Bloat**: Preserves clean discrete tool instructions by ensuring `ModelInvocationContext` uses trusted `InvocationOrigin.PLATFORM_CLASSIFY`, preventing `AgenticGuidanceInterceptor` from injecting agentic ethos instructions.
- **Option Capacity**: Forwards `max_choice_criteria` to the selected classifier API adapter.

---

### task: unified-model-pricing-catalog

```yaml
task_ref: unified-model-pricing-catalog
target: Centralize model pricing into an authoritative YAML catalog with a unified calculation engine for budget preflight and telemetry settlement, supporting prompt caching discounts
contract_revision: 3
depends_on:
- classifier-pool-dispatch
scope:
- docs/adr/0023-unified-model-catalog-multimodal-tiers-and-pool-manifest-integration.md
- docs/adr/index.md
- docs/plans/router/provider-cli-subscription-and-local-execution-architecture.md
- packages/core/src/contextunity/core/manifest/router.py
- packages/core/tests/manifest/test_router_model_pools.py
- services/forge/src/contextunity/forge/dashboard/pages/cost.py
- services/router/src/contextunity/router/cortex/compiler/node_executors/llm_request.py
- services/router/src/contextunity/router/modules/models/data/model_pricing.yaml
- services/router/src/contextunity/router/modules/models/llm/openai.py
- services/router/src/contextunity/router/modules/models/pool_executor.py
- services/router/src/contextunity/router/modules/models/pricing.py
- services/router/src/contextunity/router/modules/models/types.py
- services/router/tests/models/test_base_model.py
- services/router/tests/models/test_providers.py
- services/router/tests/unit/cortex/test_classify.py
- services/router/tests/unit/cortex/test_state_routing.py
- services/router/tests/unit/models/test_pool_executor.py
- services/router/tests/unit/models/test_pricing.py
subtasks:
- subtask_ref: pricing-schema-and-yaml-catalog
  title: Define ModelPriceEntry schema, load and validate model_pricing.yaml with complete verified rates, modalities, and capability tiers
  status: completed
  evidence: The YAML catalog validates the 2026-08-18 release cutoff, exact aliases, source citations, effective rate bands, and cache-counter contracts. Router wheel contains model_pricing.yaml; Ruff and BasedPyright pass.
- subtask_ref: two-phase-cost-calculation
  title: Implement calculate_model_cost with conservative cold-cache preflight, fast mode multipliers, and telemetry-driven cache discount settlement
  status: completed
  evidence: 'Focused pricing seam passes: cold-cache preflight, validated cache settlement, fail-closed unknown IDs, OpenAI long-context pricing, scheduled future rates, and Forge shared estimator.'
- subtask_ref: router-and-forge-unification
  title: Migrate UsageStats.estimate_cost in Router and estimate_cost in Forge to consume the unified catalog engine
  status: completed
  evidence: UsageStats.estimate_cost in Router and estimate_cost in Forge consume the unified catalog engine. Docker container isolation is preserved via graceful fallback on cost_micros when router module is absent. Ruff and BasedPyright pass cleanly.
- subtask_ref: unit-tests-and-verification
  title: Author comprehensive unit tests covering rate lookups, prompt caching discounts, fast mode, local models, and fail-closed unknown model handling
  status: completed
  evidence: 'Comprehensive unit tests authored and verified: 14 tests in test_pricing.py (rate lookups, prompt caching discounts, fast mode multipliers, local zero-cost wildcards, embeddings, and fail-closed handling), 5 tests in test_router_model_pools.py, and 30 tests in test_providers.py (updated to gpt-6-luna and get_default_model). All 49 tests pass cleanly.'
- subtask_ref: manifest-model-pool-type-field
  title: Add explicit modality type field (llm, classifier, embedding) to ModelPoolConfig in Core manifest with pool homogeneity validation
  status: completed
  evidence: 'ModelPoolConfig extended with type: ModelPoolType = Field(default=''llm'') in packages/core/src/contextunity/core/manifest/router.py. Ruff and BasedPyright pass with 0 errors, 0 warnings.'
- subtask_ref: adr-unified-model-catalog-and-pools
  title: Author and index ADR-0023 codifying catalog SSOT, capability tiers, frontier isolation, fast mode multipliers, embeddings, and pool typing
  status: completed
  evidence: ADR-0023 created at docs/adr/0023-unified-model-catalog-multimodal-tiers-and-pool-manifest-integration.md and indexed in docs/adr/index.md, establishing the authoritative catalog SSOT, frontier tier isolation, fast mode multipliers, pool modality typing, and zero-cost local execution.
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:unified-model-pricing-catalog:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 3
  candidate_tree: c94e2180bb1bab8cd5c1939dec02d7b695d29d58
  committed_oid: d12479119d58010f9d2ee2f2d2be5ac3ed510691
  accepted_at: "2026-10-18T22:37:57.554864241+00:00"
```

#### Contract and Acceptance Criteria
- **Authoritative Catalog Schema (`model_pricing.yaml`)**:
  - Declarative YAML catalog storing rates in USD per 1,000,000 tokens: `input_per_million`, `output_per_million`, `cached_input_per_million`.
  - Mandatory audit provenance per entry: `provider`, `model_type` (`llm`, `classifier`, `embedding`), `tier` (`frontier`, `reasoning`, `balanced`, `fast`, `small`, `large`), `source_url`, `pricing_url`, `verified_at`.
  - Exclusively 2026 current models: OpenAI GPT-6 Astra/Sol/Luna, Anthropic Claude Fable 5.1/Opus 5.5/Sonnet 5.5/Haiku 5.5, Google Gemini 4 Argon/3.7 Flash/2.5 Flash-Lite, Voyage AI Voyage 4/4-lite embeddings, OpenAI text-embedding-3-small/large, SubQ Snap, TypeSafe Jev, and local/free zero-rate wildcards. Groq and obsolete 5.x/4.x models purged.
- **Manifest Model Pool Typing (`packages/core/src/contextunity/core/manifest/router.py`)**:
  - `ModelPoolConfig.type`: Declares `type: Literal["llm", "classifier", "embedding"]` (default `llm`).
  - Compiler enforces pool homogeneity: every candidate model in `models` must match the pool's declared `model_type`.
- **Capability Tiers & Frontier Isolation**:
  - Four generative LLM tiers: `fast`, `balanced` (default: `openai/gpt-6-luna`), `reasoning` (default: `openai/gpt-6.1-sol`), and `frontier` (`openai/gpt-6-astra`, `anthropic/claude-fable-5-1`).
  - `frontier` models are isolated and cannot be selected by generic reasoning pools or automated fallback escalation without explicit `tier: frontier` declaration.
- **Execution Service Tiers (Fast Mode)**:
  - Multiplier support in `calculate_model_cost`: `standard` (1.0x), `fast` (2.0x for OpenAI `service_tier: "fast"` / Anthropic Fast Mode), and `flex` (0.5x for batch processing).
- **Architecture Decision Record (`ADR-0023`)**:
  - Complete accepted record in `docs/adr/0023-unified-model-catalog-multimodal-tiers-and-pool-manifest-integration.md` indexed in `docs/adr/index.md`.
- **Unified Calculation Engine (`pricing.py`)**:
  - `load_price_catalog()`: Loads and validates catalog with exact alias lookups, `model_type`, `tier`, and prefix matching.
  - `calculate_model_cost(model_key, input_tokens, output_tokens, *, cached_input_tokens=0, service_tier="standard", mode="preflight"|"settlement") -> CostEstimate`:
    - `mode="preflight"`: Evaluates cost conservatively assuming 0% cache hit (100% cold-cache base input rate) so budget preflight guarantees remain fail-closed.
    - `mode="settlement"`: Deducts `cached_input_tokens` from total input and bills them at `cached_input_per_million` (defaulting to base rate if model has no cache discount).
    - Multiplies result by service tier multiplier (2.0x for fast, 0.5x for flex).
    - `local/*` and `local-vllm/*` bypass monetary charges ($0.00).
- **De-duplication & Migration**:
  - `UsageStats.estimate_cost()` in `services/router/src/contextunity/router/modules/models/types.py` delegates directly to `ModelPriceCatalog`, deprecating and removing hardcoded `_PRICE_TABLE`.
  - `DEFAULT_OPENAI_MODEL_NAME = "gpt-6-luna"` in `services/router/src/contextunity/router/modules/models/llm/openai.py`.
  - Forge dashboard in `services/forge/src/contextunity/forge/dashboard/pages/cost.py` safely consumes the catalog without breaking Docker isolation.
- **Quality Gates**:
  - 100% test coverage in `services/router/tests/unit/models/test_pricing.py` and updated `services/router/tests/models/test_providers.py`.
  - Strict BasedPyright (`0 errors, 0 warnings`) and Ruff formatting across `packages/core` and `services/router`.

---

### task: standalone-budget-hierarchy

```yaml
task_ref: standalone-budget-hierarchy
target: Implement strict 3-level budget hierarchy (Level 1 invocation, Level 2 pool ceiling, Level 3 model pricing preflight) with schema support and virtual pool inheritance
contract_revision: 5
depends_on:
- unified-model-pool-executor
- unified-model-pricing-catalog
scope:
- packages/core/src/contextunity/core/manifest/router.py
- services/router/src/contextunity/router/modules/models/base.py
- services/router/src/contextunity/router/modules/models/budget.py
- services/router/src/contextunity/router/modules/models/pool_executor.py
- services/router/src/contextunity/router/modules/models/invocation_gateway.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py
- services/router/src/contextunity/router/service/mixins/execution/tool.py
- services/router/tests/unit/models/test_budget.py
- services/router/tests/unit/models/__init__.py
- docs/architecture/manifest-specification.md
- services/router/src/contextunity/router/modules/models/pricing.py
- services/router/src/contextunity/router/modules/models/data/model_pricing.yaml
- services/router/tests/unit/models/test_pricing.py
- services/router/tests/unit/test_execute_tool.py
- services/router/tests/models/test_base_classifier.py
- services/router/tests/unit/cortex/test_classify.py
- services/router/tests/unit/cortex/test_router_censor_runtime.py
- services/router/src/contextunity/router/modules/models/classifier/fallback.py
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:standalone-budget-hierarchy:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 5
  candidate_tree: 9dbd6a85744422252005a9797dbc5f3b670b15bf
  committed_oid: 421f65d3a81af61fbb29291ad0d30ef6a5387758
  accepted_at: "2026-10-19T11:53:03.792291538+00:00"
```

#### Contract and Acceptance Criteria
- **Schema Admission**: Add typed `budget` block (`BudgetConfig` with `max_cost_micros`, `currency`) to `ModelPoolConfig` and `RouterConductorConfig` in `packages/core/src/contextunity/core/manifest/router.py`.
- **Level 1 (Invocation Limit)**: Caller or tool declaration can define `max_cost_micros`.
- **Level 2 (Pool & Project Ceiling)**: Pool enforces cumulative and per-invocation spend limits. Standalone tools declaring a single model compile into implicit virtual pools (`__virtual__/<tool_id>`) that inherit the project's C1 budget ceiling.
- **Level 3 (Model Pricing Preflight)**: `BaseModel` defines `estimate_cost(request: ModelRequest) -> int` (micros). Prior to initiating network I/O, `BudgetManager` preflights the estimated cost against remaining budget; if exceeded, raises `ModelBudgetExceededError` fail-closed without provider I/O.
- **Provider Output Bounds**: The authoritative model catalog records each billed LLM's `max_output_tokens` from its provider API contract with source provenance. Preflight uses this bound when the request and provider configuration supply no narrower output limit; unverified bounds fail closed.
- **Classifier Provider Settings**: Structured LLM classification resolves output limits through the existing per-candidate/provider settings path, with the same precedence as other model calls. Remove the fixed 256-token output limit; absent an explicit effective limit, preflight uses the catalog API bound. The later `purge-legacy-fallback-wrappers` task retains ownership of replacing the legacy wrapper and must preserve this settings behavior.
- **Accounting & Parity**: Standalone tool invocations participate in the same budget reservation and tracking semantics as graph nodes.

---

### task: execute-tool-durable-traces

```yaml
task_ref: execute-tool-durable-traces
target: Connect ExecuteTool RPC to Brain Durable Execution Trace pipeline emitting TerminalTraceSnapshot, with secondary OTLP telemetry forwarding
contract_revision: 4
depends_on:
- classifier-pool-dispatch
scope:
- services/router/src/contextunity/router/service/mixins/execution/tool.py
- services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_finalizer.py
- services/router/tests/unit/test_execute_tool_traces.py
- tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py
- services/router/tests/unit/test_execute_tool.py
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:execute-tool-durable-traces:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 4
  candidate_tree: 3a91fceaec41205c96a64a2fdcdc35b999003bd0
  committed_oid: 25e60b6258d8535ff8e4be75b828f3c142cc2697
  accepted_at: "2026-10-19T13:49:30.570615727+00:00"
```

#### Contract and Acceptance Criteria
- **RunRecorder Lifecycle**: `ExecuteTool` initializes `RunRecorder` and sets execution scope upon request start.
- **TerminalTraceSnapshot**: Produces an immutable `TerminalTraceSnapshot` with prompt evidence (redacted preview), duration, provenance, and terminal outcome status.
- **Brain Persistence**: Persists trace to Brain `LogTrace` via `finalize_runtime_evidence` / `finalize_terminal_trace`, verifying tenant, project, and permissions before returning receipt.
- **Secondary OTLP Export**: Secondary technical export to OpenTelemetry via `export_terminal_trace_optional` executes strictly *after* successful Brain persistence and isolates exporter errors from the RPC result.
- **Failure Resilience**: Persistence errors preserve underlying tool execution failures while guaranteeing context cleanup.
- **Transport Proof**: Exercise `ExecuteTool` through the existing in-process gRPC trace roundtrip harness, verifying Brain persistence and readback under authenticated tenant, project, and permission checks.
- **Service Identity**: Pass the verified caller's `token.user_id` as the terminal trace's `effective_user_id`, including `None` for service callers. Preserve the recorder's verified principal identity.
- **Protected Capture Admission**: With runtime evidence enabled, reject resolved `brain_protected` capture for a caller without `user_id` before tool or provider execution, for both `required` and `best_effort`. Restore runtime and execution contexts on rejection.
- **Deferred Artifact Support**: Full service-principal support for protected artifacts belongs to a separate task. Preserve the current Brain authorization, artifact identity, and unavailable-reference contracts.

---

### task: streaming-state-machine-refactor

```yaml
task_ref: streaming-state-machine-refactor
target: Move existing text-stream lifecycle and accumulation from ModelInvocationGateway into BaseLLM while preserving ModelStreamEvent behavior
contract_revision: 3
depends_on:
- unified-model-pool-executor
scope:
- services/router/src/contextunity/router/modules/models/base.py
- services/router/src/contextunity/router/modules/models/streaming.py
- services/router/src/contextunity/router/modules/models/invocation_gateway.py
- services/router/src/contextunity/router/modules/models/registry/fallback.py
- services/router/tests/unit/models/test_streaming_state_machine.py
- docs/adr/0022-unified-model-pools-execution-strategies-and-gateway-decomposition.md
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:streaming-state-machine-refactor:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 3
  candidate_tree: 11bd62026e53294b620fab4c7161b607919958b5
  committed_oid: d2b9fa6e8b4132af7d7235cef04986f9311037b2
  accepted_at: "2026-10-19T16:33:51.737795115+00:00"
```

#### Contract and Acceptance Criteria
- **Text Stream Ownership**: `BaseLLM` returns a per-invocation `ModelStream` tracking `START`, `CHUNK`, optional `USAGE`, and terminal `COMPLETE` / `ERROR`. Text delta events update `CHUNK` state. LLM tool calls remain discrete atomic graph steps through `_generate` / `ainvoke`.
- **Model-Owned Completion**: Text accumulation, provider final-text precedence, and final usage data reside in the model layer. Provider adapters retain SDK/SSE framing and provider-specific chunk handling.
- **Gateway Decoupling**: `ModelInvocationGateway.stream` and `stream_attempt` yield the current `AsyncIterator[ModelStreamEvent]`; gateway accounting and terminal observers consume model-owned completion data.
- **Event Compatibility**: Preserve existing event types, order, and count, including streams without `FinalTextEvent`, optional usage, and empty streams. Preserve existing error propagation and provider final-text precedence.
- **Lifecycle Compatibility**: Preserve cancellation and early-close cleanup, per-stream isolation, guidance, fallback behavior, budget reservation/settlement, and complete response evidence for terminal observers.
- **Fallback Stream Compatibility**: Remove the redundant `FallbackModel.stream` forwarding override so fallback streams inherit the model-owned completion interface. Preserve fallback strategy execution in `_stream`; full wrapper removal remains owned by `purge-legacy-fallback-wrappers`.
- **Architecture Documentation**: ADR-0022 §5 describes text-only streaming and atomic tool execution with the current runtime API names.

---

### task: purge-legacy-fallback-wrappers

```yaml
task_ref: purge-legacy-fallback-wrappers
target: Purge obsolete FallbackModel, fallback_context, and legacy observer mechanics from Router model registry and gateway
contract_revision: 2
depends_on:
- unified-model-pool-executor
- classifier-pool-dispatch
scope:
- services/router/src/contextunity/router/modules/models/registry/main.py
- services/router/src/contextunity/router/modules/models/registry/fallback.py
- services/router/src/contextunity/router/modules/models/classifier/fallback.py
- services/router/src/contextunity/router/modules/models/invocation_gateway.py
- services/router/tests/models/test_invocation_fallback_gateway.py
- services/router/src/contextunity/router/modules/models/fallback_context.py
- services/router/src/contextunity/router/modules/models/registry/__init__.py
- services/router/src/contextunity/router/modules/models/registry/types.py
- services/router/src/contextunity/router/modules/models/langchain_gateway.py
- services/router/src/contextunity/router/modules/models/model_io_capture.py
- services/router/src/contextunity/router/modules/models/runtime_gateway.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql_planner.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql_verifier.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/parallel.py
- services/router/src/contextunity/router/cortex/compiler/node_executors/telemetry.py
- services/router/src/contextunity/router/cortex/consolidation/runner.py
- services/router/src/contextunity/router/modules/transformers/keyphrases.py
- services/router/src/contextunity/router/modules/transformers/ner.py
- services/router/tests/models/test_base_classifier.py
- services/router/tests/models/test_providers.py
- services/router/tests/models/test_model_registry.py
- services/router/tests/models/test_langchain_gateway.py
- services/router/tests/models/test_invocation_gateway.py
- services/router/tests/unit/test_fallback_logic.py
- services/router/tests/unit/fallback_logic_support.py
- services/router/tests/unit/models/test_streaming_state_machine.py
- services/router/src/contextunity/router/service/mixins/execution/tool.py
- services/router/tests/unit/test_execute_tool.py
- services/router/src/contextunity/router/modules/models/README.md
- docs/adr/0019-router-model-hierarchy-providers-and-capability-dispatch.md
- services/router/tests/models/test_classifier_budget.py
status: completed
receipt:
  run_id: R-102
  node_cursor: "task:purge-legacy-fallback-wrappers:deliver"
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 2
  candidate_tree: cfc1c98b21801090b4c44457322a15aa0b2e60a5
  committed_oid: e274ec31a3484b3c802054e1d58b20c12b5c9d1b
  accepted_at: "2026-10-19T19:08:16+00:00"
```

#### Contract and Acceptance Criteria
- **Class Removal**: Remove `FallbackModel`, `StructuredOutputLLMClassifier`, `fallback_context`, and their observer bridges and exports.
- **Clean Registry**: Resolve ordered, deduplicated native LLM candidates with the existing `ModelPoolCandidate` contract. Execute multi-candidate policies through `ModelPoolExecutor` with canonical `fallback`, `first_win`, and `parallel` strategies; preserve credential, capability, retry, and budget boundaries.
- **ExecuteTool Pool Preservation**: Ingress execution seam (`tool.py`) preserves declared tool pools and candidate lists without pre-selecting `candidates[0].model` into `merged_config["model"]`. Tool execution forwards the full pool to `classify.py` to enable multi-candidate fallback and first_win execution. Admitted caller model overrides apply strictly to that invocation when the candidate is in the pool.
- **Gateway Retry De-duplication**: Remove duplicate internal retry loops in `ModelInvocationGateway.generate` and native classifier loops in `invocation_gateway.py`. Ingress methods delegate retries exclusively to `RetryExecutor` and candidate orchestration to `ModelPoolExecutor`.
- **Modality Validation (`pool.type`)**: Manifest compilation and platform tool resolvers enforce `ModelPoolConfig.type` fail-closed. Classify tools reject named non-classifier pools before candidate dispatch. Direct LLM declarations retain structured classification through compiler-created virtual pools; a manifest-authored virtual-looking pool name does not grant this exception.
- **Frontier Tier Escalation Prevention**: `resolve_llm_candidates()` strictly excludes `tier: frontier` models from implicit global fallback addition unless explicitly declared in the manifest pool or requested by authorized override.
- **Formal Virtual Pools**: Standalone tools declared under `router.tools.<tool_id>` with a direct model and no pool compile through `ExecuteTool` into formal `__virtual__/<tool_id>` pools evaluated under `fallback` strategy. Virtual pools apply strictly to the `ExecuteTool` standalone ingress seam and do not alter internal Cortex graph node executors or transformers.
- **Production Callers**: Migrate the six live registry-wrapper consumers and their typed helper propagation to native candidate execution. Single-response consumers use `fallback`; pool `parallel` results retain their typed map contract.
- **Gateway Ownership**: Preserve the public single-model generation and text-stream interfaces. Pool generation uses the existing candidate executor and single-attempt accounting boundary, with one observer path and no nested retry or duplicate budget charge. Preserve model-owned stream completion and cleanup.
- **Structured LLM Classification**: Use native `create_llm` execution with the shared typed request/result codec and remove classifier observer wrappers. Preserve all 43 current `platform:classify` cases, including validation, instructions, credentials, budget preflight, and output-token configuration.
- **Coverage and Documentation**: Map retired wrapper tests to retained production-seam coverage, preserve unique failure and cleanup dimensions, and update the model guide and ADR-0019 to the current execution owners.
- **Zero Legacy Compatibility Regressions**: Remove dead wrapper APIs, imports, and registry strategy aliases. Leave unrelated C0 configuration schemas unchanged.

#### Delivery exception — 2026-10-19

The user authorized delivery past the ACDD blocker for this task. Implementation
and independent correctness, architecture, and proof reviews are complete. Forge
BUILD remains blocked by `TASK_SCOPE_INCOMPLETE`: signature validation attempts
to read the intentionally deleted `fallback_context.py`. Formal REVIEW and
DELIVER remain pending; this exception records a manual feature-branch delivery.
The separate Forge repair was cancelled and its task, worktree, and branch removed.

Verification after the final source/test edit:

- `python3 scripts/test_gate.py pre-push </dev/null` exited 0 with
  `CU_REQUIRE_LIVE=0`: 5,253 passed, 0 failed, 1 skipped. Lean-CTX archive:
  `a5e2d8ac4d753047` (Forge blackboard 1239 and 1247).
- Router owner suite: 1,805 passed; architecture: 39 passed; classifier pair:
  28 passed. Changed Python paths passed Ruff formatting/lint and BasedPyright
  with 0 errors, warnings, or notes.
- Normal and importlib Router collection matched: 1,805 selected cases and
  1,458 normalized IDs. Retired coverage mapping, mutation results, and final
  independent reviews are recorded in Forge blackboard 1227, 1243, and 1245.
- User authorization and Forge cleanup are recorded in Forge blackboard 1252.
  No Forge gate receipt is asserted by this delivery exception.

#### Reopened acceptance repairs — 2026-10-19

The five acceptance repairs above passed their recorded checks on 2026-10-20.
Subsequent source audit reopened two gaps: compact standalone model references
at registration admission, and mixed Shield/platform credentials in classifier
pools. The user's per-model credential resolution is recorded in Forge blackboard
1336. These gaps passed focused regressions, independent review, and the fresh
ordinary gate recorded below.
The preceding delivery evidence belongs to `e274ec31a`; the repair evidence below
applies to the current worktree. The user's direct LLM classification clarification
is recorded in Forge blackboard 1277.

- ExecuteTool preserves complete named pools and creates `__virtual__/<tool_id>`
  for registered standalone tools with a direct model. Virtual compilation is
  confined to this ingress seam, as required by INV-VIRTUAL-POOL-COMPILATION.
- Gateway delegates retries to `RetryExecutor` and candidate orchestration to
  `ModelPoolExecutor`. Named classify pools require classifier modality; direct
  standalone LLM classification retains structured output. Catalog validation
  enforces pool modality, and implicit global fallback excludes frontier models.
- Provider output bounds reach both budget preflight and the actual SDK request.
  ExecuteTool regressions cover multi-candidate fallback/first_win, generic
  registered tools, caller metadata spoofing, and invocation-local settings.
- Final `python3 scripts/test_gate.py pre-push </dev/null` with
  `CU_REQUIRE_LIVE=0` exited 0: Router 1,824 passed; root 268 passed. All twelve
  selected owners passed. Lean-CTX archive: `92dcfbf8d4a15314`.
- Focused repair tests: 123 passed. After the final fixture visibility repair,
  ExecuteTool, trace, and budget modules also passed independently (26, 22, and
  26 cases). Changed Python paths passed Ruff check/format and BasedPyright with
  0 errors, warnings, or notes. Earlier interrupted and failed runs are retained
  as such in Forge blackboard; they are superseded by the final successful run.
- Independent Gateway/registry, architecture, and cumulative proof reviews have
  no remaining in-scope findings (Forge blackboard 1316, 1320, and 1328).
  Deliberate-break regressions and production-seam evidence are recorded there.

The subsequent credential and compact-reference repair adds per-model managed
key availability, explicit `None` selection of platform credentials, and rejection
of blank references. Explicit Shield references fail closed when Shield is
unavailable, including local mode. Compact standalone references are split before
catalog admission, preserving a separately declared reference's precedence.
The focused four-module run passed 111 cases. Budget fixtures now supply their
synthetic native-provider keys through RouterConfig; all 26 budget cases passed
without changing budget assertions. Incremental independent review is clear.
The final ordinary `pre-push` gate exited 0 (Lean-CTX archive
`2dea490c6bc60b58`): Router 1,835 passed, root 268 passed, all twelve selected
owners passed. All 17 changed Python files match the frozen verification hashes.
The preceding cancelled and failed attempts remain recorded in Forge blackboard.

#### Final repair handoff — 2026-10-20

The final ordinary pre-push gate exited 0 on the repair source (Lean-CTX archive
`2dd14943e9054a56`): all twelve selected owners ran, Router had 1,876 passing
tests, and root ordinary had 268. Brain had 1,114 passing tests and one existing
skip; this is not a zero-skip verification claim. All 58 changed Python files
passed Ruff check, format check, and BasedPyright with zero errors, warnings,
or notes. Router in-process transport passed four cases (`2acdeb376e7f5567`).
Independent repair reviews are recorded in the R-102 Forge blackboard.

Root in-process verification recorded 432 passes and one failure
(`3fe854f1434783fb`): a valid URL-safe service token ID can be rejected as
`principal_id`. The user deferred this repair to P-001. The open issue is
[DEF-002](../../plans/deferred-backlog.md#def-002-issued-token-id-rejected-as-a-service-principal),
with follow-up `contextunity/P-001:principal-token-identity-alignment`.
The temporary validator/test change was reverted; its passing results do not
verify the delivered source. An earlier ordinary gate attempt was cancelled
(`0c2de469037cb8fd`, exit 130); the final successful rerun above supersedes it.

DEF-001 is a separately deferred handler-cleanup issue reproduced without the
production auth interceptor; production reachability is unconfirmed. It has no
blocking R-102 admission. Neither deferred issue is asserted fixed here.
This handoff records the reviewed repairs and explicit deferrals, not an
all-green root integration result or an automated milestone completion receipt.

Formal Forge BUILD, REVIEW, and DELIVER remain pending under the existing user
exception for the deleted-file validator blocker. This verification
record does not assert a Forge delivery receipt.


