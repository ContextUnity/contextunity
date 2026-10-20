---
id: R-102
title: Unified Model Execution Engine, Model Pools, and Dynamic Strategies
doc_type: contract
repository: contextunity
project: contextunity
status: active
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
started_at: 2026-10-18T05:00:00+00:00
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
proof_policy: seam-test-first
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
  contract_revision: 2
  passed_at: 2026-10-18T14:57:48.418510917+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/models/test_subq_classifier.py -q --tb=line
      exit_code: 0
      tests_passed: 25
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Candidate ceb409c contains the same seven admitted paths as prior reviewed candidate 0b2c980. git diff-tree between snapshots shows only classifier/subq.py changed, and its diff is formatter-only line wrapping. Baseline HEAD remains 14ec8bc. Unrelated dirty/untracked files remain outside the snapshot and unstaged.
        claims:
          applicable: true
          evidence: 'Prior full source/registry/config/transport/test review at revision 4 passed. Current source differs only by line wrapping with no semantic change. Build revision 6 receipt: focused SubQ seam test 25 passed, 0 failed. Ruff format --check and Ruff lint on changed files pass; prior BasedPyright had 0 errors/warnings.'
        concurrency:
          applicable: false
          evidence: No shared task state, transaction, lock, or concurrent receipt code changed. Formatting repair adds no behavior.
        project_isolation:
          applicable: false
          evidence: No workspace/project database, Git, symlink, or path-resolution code changed. Snapshot stays within Router's admitted task paths.
        administration:
          applicable: false
          evidence: No schema migration, profile pin, privileged delivery code, hook, or historical receipt changed. The previously failing formatting gate is now clean by direct check.
  decision: pass
  rollup:
    verified_invariants:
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
    architectural_notes: []
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: not_applicable
        paths: accepted
        project_isolation: not_applicable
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
proof_policy: seam-test-first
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
  contract_revision: 3
  passed_at: 2026-10-18T15:12:17.865599208+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/unit/cortex/test_classify.py -q --tb=line
      exit_code: 0
      tests_passed: 33
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: 'Re-reviewed candidate a20b372 against previously accepted 2e5bbe5: exactly one scoped hunk removes an extra blank line at test_classify.py:744. Candidate root snapshot still contains only four admitted files; all current scoped blobs match candidate hashes. Unrelated pre-existing dirty files are unchanged. Scoped git diff --check passed.'
        claims:
          applicable: true
          evidence: Prior source review of draft 972/ADR-0019/0022 and production seam remains valid because the only new change is whitespace in test_classify.py. Compiled-node capacity test still reaches real registry and SubQ adapter, verifying ConfigurationError and zero HTTP on overflow. Accepted build proof reports 33/33 classify tests. Read-only Ruff format --check confirms test_classify.py is formatted.
        concurrency:
          applicable: false
          evidence: No shared mutable state, transaction, receipt, or concurrency implementation changed; repair is one blank-line deletion in a test.
        project_isolation:
          applicable: true
          evidence: Candidate remains confined to the ContextUnity Router task's four admitted files and active worktree; production tenant/config routing is unchanged from the prior accepted review.
        administration:
          applicable: false
          evidence: Repair changes no protected configuration, migration, ACDD profile, credentials, Git code, or administrative path. Forge delivery owns the auto-commit and receipt.
  decision: pass
  rollup:
    verified_invariants:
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
    - 'INV-TOOL-API-CAPACITY: The classify invocation declares max_choice_criteria in tool settings and Router forwards it to the selected classifier API invocation configuration. The API adapter raises ConfigurationError before HTTP when serialized criteria exceed that setting, counting reserved API choices such as __no_match__. Capacity is not imposed by Core, Commerce, or provider-global defaults.'
    architectural_notes: []
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: not_applicable
        paths: accepted
        project_isolation: accepted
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
proof_policy: seam-test-first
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
  contract_revision: 2
  passed_at: 2026-10-18T15:49:04.444567173+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/models/test_base_classifier.py services/router/tests/models/test_providers.py services/router/tests/models/test_invocation_gateway.py services/router/tests/models/test_invocation_fallback_gateway.py -q --tb=line
      exit_code: 0
      tests_passed: 80
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Independent audit confirms candidate ade63fe changes only the admitted test_base_classifier.py beyond the prior candidate; all four admitted worktree files match the snapshot. Scoped diff check is clean.
        claims:
          applicable: true
          evidence: The stream regression now sizes budget through public AgenticGuidancePolicy.resolve/apply; it matches gateway _apply_guidance at invocation_gateway.py:704-717, with empty metadata/provider_config in this request. The preflight cost formula and model key match production source. The actual stream remains the reservation/reuse consumer.
        concurrency:
          applicable: true
          evidence: The unchanged concurrent classifier seam at test_base_classifier.py:727-785 proves atomic admission. Independent audit confirms all four preflight callers release reservations on terminal paths; streaming test retains success, ErrorEvent, provider error, cancellation, and early-close cases.
        project_isolation:
          applicable: true
          evidence: Recorder-keyed reservation state remains protected by the global lock at invocation_gateway.py:106-162; candidate introduces no path/workspace/config changes. No dedicated two-recorder test exists; keying is unchanged and verified in source.
        administration:
          applicable: false
          evidence: No profile, migration, receipt, or Git policy surface changed; Forge delivery hooks govern the receipt and commit.
  decision: pass
  rollup:
    verified_invariants:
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
    architectural_notes: []
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: accepted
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
proof_policy: seam-test-first
contract_revision: 2
depends_on:
- model-invocation-gateway-refactor
scope:
- services/router/src/contextunity/router/modules/models/retry_executor.py
- services/router/src/contextunity/router/modules/models/base.py
- services/router/tests/unit/models/test_retry_executor.py
status: completed
receipt:
  contract_revision: 2
  passed_at: 2026-10-18T17:12:59.550262806+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests --ignore=services/router/tests/integration -m 'not integration and not integration_live and not slow' -q --tb=line --strict-markers --timeout=60
      exit_code: 0
      tests_passed: 1692
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Independent audit verified frozen snapshot e5695a1 contains exactly seven admitted paths and each blob SHA256 matches the current worktree.
        claims:
          applicable: true
          evidence: 'Contract rev 2, addendum 994 and decisions 995/996 verified: typed 5xx causes retained, 400 fatal, last-error/deadline semantics preserved, pool wiring remains deferred per blackboard 990.'
        concurrency:
          applicable: true
          evidence: RetryExecutor keeps attempt and absolute deadline state invocation-local; no shared retry state introduced.
        project_isolation:
          applicable: false
          evidence: No project context, project state, or budget handling changed in this task.
        administration:
          applicable: false
          evidence: No administrative or lifecycle surface changed.
  decision: pass
  rollup:
    verified_invariants:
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
    architectural_notes:
    - 'deferred: {"kind":"production-caller-defer","owner_task":"contextunity/R-102:unified-model-pool-executor","owner_scope":["services/router/src/contextunity/router/modules/models/pool_executor.py","services/router/src/contextunity/router/modules/models/types.py","services/router/tests/unit/models/test_pool_executor.py"],"dependency":"unified-model-pool-executor depends_on retry-executor","deferred_work":"Wire RetryExecutor into ModelPoolExecutor fallback/direct candidate transport attempts and prove the production call path there.","evidence":"Forge task inspect confirms this owner task''s admitted pool_executor.py scope and direct dependency on retry-executor. Repository delivery-readiness allows a helper without its production caller only under an explicitly owned defer."}'
    - 'decisions: {"kind":"review_repair_contract_approval","task_id":"contextunity/R-102:retry-executor","base_accepted_contract_revision":2,"accepted_contract_message_id":989,"approved_addendum_message_id":994,"gate_state":"build","gate_rewind":"Forge reopen/reset leaves the task at build. This decision records the approved repair clarification for the active build; it does not claim the contract gate was re-passed or alter the task contract_revision.","authority_and_source":"The hard total timeout is required by RetryPolicy.timeout_sec at packages/core/src/contextunity/core/manifest/router.py:361-407. ADR-0022 §3 (lines 81-90) requires 429, provider 5xx, and network timeouts retryable while 400/auth/budget/schema errors fail fast. R-102 retry task acceptance lines 373-380 requires retryable 5xx and fatal 400. Live adapters currently map all response.is_error beyond 429/auth to generic ModelError; BaseModel._error_to_trigger maps typed HTTPStatusError 5xx but does not inspect __cause__.","findings":[{"id":"R102-RETRY-DEADLINE","origin":"introduced-regression","invariant":"One RetryExecutor.execute call stays within one RetryPolicy.timeout_sec candidate budget across attempts and backoff; no operation starts at/after the deadline; late success is a timeout; an existing retryable operation failure blocked by the deadline is re-raised by identity.","owner":"RetryExecutor","sources":["core RetryPolicy timeout_sec description at router.py:402-406","candidate retry_executor.py:26-52 lacks elapsed-time/deadline checks","BaseLLM.generate and BaseClassifier.classify_with_usage check elapsed time before retry"]},{"id":"R102-PROVIDER-TRANSIENT-CLASSIFICATION","origin":"incomplete-remediation","invariant":"For Jev classifier, OpenAI Decisions classifier, SubQ classifier, and JevAILLM, real 5xx and typed network/timeout causes reach BaseModel as retryable; non-rate-limit 4xx and unknown causes remain fatal.","owner":"four provider adapters plus BaseModel._error_to_trigger","sources":["AST positive scan: response.is_error branches found in all four admitted adapters","AST cause-wrapper scan: all four adapters retain typed causes for non-timeout RequestError as ModelError.__cause__","BaseModel._error_to_trigger maps raw HTTPStatusError 5xx but does not traverse causes","ADR-0022 §3 and retry task acceptance lines 373-380"]}],"callers_and_deferred":"Existing BaseLLM/BaseClassifier and ModelInvocationGateway retry loops call BaseModel.is_retryable; code_map impact on RetryExecutor.execute currently resolves only its three unit tests. Blackboard 990 defers RetryExecutor production wiring to unified-model-pool-executor (pool_executor.py), which depends on this task. Do not modify that caller-owned scope here.","approved_scope":["services/router/src/contextunity/router/modules/models/retry_executor.py","services/router/src/contextunity/router/modules/models/base.py","services/router/tests/unit/models/test_retry_executor.py","services/router/src/contextunity/router/modules/models/classifier/jev.py","services/router/src/contextunity/router/modules/models/classifier/openai.py","services/router/src/contextunity/router/modules/models/classifier/subq.py","services/router/src/contextunity/router/modules/llm/jevai.py"],"regression_and_mutation_matrix":["Remove deadline check after a slow retryable operation: test must assert no sleep/next call and exact exception identity.","Allow proposed backoff to reach or pass deadline, or skip post-sleep deadline recheck: test must assert no sleep/next operation and preserve latest error.","Accept success at or after deadline: test must assert ModelTimeoutError at equality and after.","Map provider 5xx to generic ModelError or erase response status: real MockTransport 5xx-then-success tests for all four adapters must cease retrying and fail.","Treat generic 4xx as transient: 4xx-one-request tests for all four adapters must detect the extra attempt.","Ignore typed __cause__ or infer from unknown cause/message: typed timeout/network retry tests and unknown-cause fail-fast test must fail."],"delivery_reconciliation":"Milestone retry task text says ModelExhaustedError after attempts, while accepted Contract 989 and existing build test require re-raising the original final exception unchanged. Per authority ordering, the accepted task Contract governs this task. Pool-wide ModelExhaustedError aggregation remains owned by the downstream pool executor."}'
    - 'decisions: {"kind":"decision_correction","supersedes_message_id":995,"task_id":"contextunity/R-102:retry-executor","field":"approved_scope","corrected_scope":["services/router/src/contextunity/router/modules/models/retry_executor.py","services/router/src/contextunity/router/modules/models/base.py","services/router/tests/unit/models/test_retry_executor.py","services/router/src/contextunity/router/modules/models/classifier/jev.py","services/router/src/contextunity/router/modules/models/classifier/openai.py","services/router/src/contextunity/router/modules/models/classifier/subq.py","services/router/src/contextunity/router/modules/models/llm/jevai.py"],"note":"The prior decision message 995 had a typo in the JevAILLM path; this corrected path matches the admitted scope and addendum 994."}'
    - 'decisions: {"worker_id":"codex-r102-retry-executor-failure-repair-20261018","claim_revision":15,"contract_revision":2,"decision":"Preserve the typed HTTPStatusError for provider 5xx as the cause of a model-level error at the BaseClassifier public boundary. BaseModel trigger classification must recognize a nested HTTPStatusError 5xx as network-retryable and keep nested non-rate 4xx fatal. This lets platform:classify consume its established ModelError boundary while standalone RetryExecutor still receives an unchanged terminal operation exception.","evidence":"Forge delivery gate ran 1691 Router tests; services/router/tests/unit/cortex/test_classify.py::test_router_failure_returns_uncertain_without_local_selection failed because the typed MockTransport 503 escaped as raw HTTPStatusError. That platform test is owned by classifier-pool-dispatch and cannot be added to this task scope; the repair stays within the already admitted BaseModel.py and test_retry_executor.py paths.","scope":"No scope change. Files remain limited to current seven admitted paths."}'
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: not_applicable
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
proof_policy: seam-test-first
contract_revision: 1
depends_on:
- model-invocation-gateway-refactor
scope:
- services/router/src/contextunity/router/modules/models/agentic_guidance.py
- services/router/tests/unit/models/test_agentic_guidance.py
status: completed
receipt:
  contract_revision: 1
  passed_at: 2026-10-18T17:22:54.261761706+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/unit/models/test_agentic_guidance.py -q --tb=line
      exit_code: 0
      tests_passed: 1
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Frozen candidate diff contains only the admitted agentic_guidance.py change (+2 lines) and new unit test (+24 lines); both current blob IDs exactly match candidate blobs. No out-of-scope candidate changes.
        claims:
          applicable: true
          evidence: apply() now requires required evidence.descriptor to equal the active signed release descriptor before injecting its content. The new regression reaches the real policy method and proves cross-release evidence is rejected; existing policy/gateway suites cover required and forbidden paths. Gateway resolves/applies with the same pinned policy, so this hardens the policy method rather than fixing a currently reachable gateway mismatch.
        concurrency:
          applicable: true
          evidence: No mutable shared state or concurrency mechanism changed; release is frozen and policy is pinned per gateway.
        project_isolation:
          applicable: false
          evidence: No project, tenant, workspace, path, or budget handling changed.
        administration:
          applicable: false
          evidence: No profile, migration, administrative, or delivery control behavior changed.
  decision: pass
  rollup:
    verified_invariants:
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
    architectural_notes:
    - 'decisions: {"decision":"Keep the admitted release-binding invariant. Independent contract audit confirms apply() does not compare required evidence.descriptor with the policy''s active release, and SDK evidence validation permits either trusted release.","production_caller_caveat":"Current ModelInvocationGateway._apply_guidance and invoke_tool_bound resolve and apply evidence using the same pinned policy. The cross-release mismatch is not currently reachable through those gateway routes; this task hardens the AgenticGuidancePolicy.apply method contract for direct or future internal use.","scope":"No expansion. Changes remain limited to agentic_guidance.py and test_agentic_guidance.py."}'
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: not_applicable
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
proof_policy: seam-test-first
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
  contract_revision: 3
  passed_at: 2026-10-18T17:40:57.990625572+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/unit/models/test_pool_executor.py -q --tb=line
      exit_code: 0
      tests_passed: 18
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: 'Snapshot 5518f85 contains exactly the three admitted paths: pool_executor.py, types.py, test_pool_executor.py. Their working-tree blob hashes match snapshot blobs be33d922, 4be70c84, cfc2a705. HEAD remains baseline c90e782; pre-existing ADR/Commerce dirty paths are outside this candidate. Scoped diff has no whitespace errors.'
        claims:
          applicable: true
          evidence: types.py:29 and :415 define/export ModelPoolStrategy; test_pool_executor.py:26-28 asserts the explicit export, closing R102-POOL-STRATEGY-EXPORT. pool_executor.py:56-95 validates strategy/candidate identity and dispatches direct/fallback/first_win/parallel; :97-133 delegates per-candidate retry and fails immediately on non-retryable errors; :135-190 races/cancels or gathers by candidate ID. Candidate model and settings remain paired at :37-43 and passed at :104-107. Scoped tests exercise the real executor, retry boundary, errors, identity/settings, and cancellation. Accepted build rev7 proof records 18 passed, 0 failed against this exact snapshot.
        concurrency:
          applicable: true
          evidence: pool_executor.py:142-163 creates per-execution tasks, uses FIRST_COMPLETED, drains losers, and propagates caller cancellation; :176-190 gathers all outcomes and drains on cancellation. :206-215 cancels and awaits unfinished tasks. No shared mutable pool state or task receipt handling is introduced; tests at :211-259 and :327-392 exercise race and cancellation behavior.
        project_isolation:
          applicable: false
          evidence: This scoped change adds only Router-local pool execution and types. pool_executor.py:37-43 carries each resolved model and its local settings; :83-85 rejects duplicate candidate identities. Workspace/profile/path/tenant resolution is not changed by these three files.
        administration:
          applicable: false
          evidence: This scope changes no schema migration, ACDD profile, task receipt, Git delivery, or privilege controls. The candidate snapshot has exactly the three admitted Router files; parent baseline is c90e782. Delivery receipt and hooks remain Forge-owned.
  decision: pass
  rollup:
    verified_invariants:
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
    architectural_notes:
    - 'decisions: {"decision":"ModelPoolExecutor.execute must require retry_policy: RetryPolicy explicitly. The executor cannot select a hidden default; later production callers must pass the resolved Router policy.","rationale":["RetryExecutor requires a RetryPolicy for candidate-level retries and its deadline.","Pool execution remains modality agnostic through the candidate operation callback.","The builder should update the initial seam scaffold/test to pass RetryPolicy(max_attempts=1) and verify policy forwarding."],"scope":"No task scope expansion. Only existing admitted files."}'
    - 'decisions: {"decision":"Fallback failover eligibility includes ModelQuotaExhaustedError even though BaseModel marks quota errors non-retryable. RetryExecutor must not retry quota on the same candidate; ModelPoolExecutor may advance once to the next candidate.","rationale":["Milestone invariant INV-FALLBACK-STRATEGY explicitly includes quota as a candidate transition trigger.","BaseModel.is_retryable currently treats ModelQuotaExhaustedError as fatal for same-candidate retry.","Keep these semantics distinct: per-candidate retry eligibility versus cross-candidate failover eligibility."],"required_test":"A ModelQuotaExhaustedError from candidate A skips A and returns candidate B''s successful result; a fatal authentication/schema/bad-request error propagates without invoking B.","scope":"No task scope expansion and no BaseModel or core config changes."}'
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: not_applicable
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
proof_policy: seam-test-first
contract_revision: 4
depends_on:
- unified-model-pool-executor
scope:
- services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py
- services/router/tests/unit/cortex/test_classify.py
status: completed
receipt:
  contract_revision: 4
  passed_at: 2026-10-18T19:44:29.038894541+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/unit/cortex/test_classify.py -q --tb=line
      exit_code: 0
      tests_passed: 37
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Reviewed frozen snapshot c16fc72. `git ls-tree -r --name-only c16fc72` contains exactly the admitted `classify.py` and `test_classify.py`; both working-tree files match the snapshot. Current dirty paths `docs/milestones/R-102-model-execution-engine.md`, `services/router/src/contextunity/router/modules/models/pool_executor.py`, `.../models/types.py`, and `services/router/tests/unit/models/test_pool_executor.py` are outside the candidate snapshot. No edits were made.
        claims:
          applicable: true
          evidence: In the snapshot, `classify.py:181-220` resolves tenant and declared tool/pool/model; `:241-280` validates prompt/capacity before model construction; `:282-305` builds candidate-local models/settings; `:307-350` invokes `ModelPoolExecutor.execute` with the declared strategy and calls the runtime gateway with `ModelInvocationContext.platform_classify()`. `:353-387` reads the registered project Router config or the active graph config, and `:390-434` validates tool declarations/settings. `test_classify.py:528-640` wraps the real executor and proves candidate prompt, strategy, credential tenant path, and output; `:643-705` proves manifest prompt precedence; `:720-765` proves invalid pools/overrides fail before model construction or provider I/O. Forge build proof reports 37/37 focused tests passing; supplemental build note 1016 reports 54/54 classifier/pool tests and the Commerce in-process registration test passing. That Commerce test exercises manifest bundle -> RegisterManifest -> Router SDK ExecuteTool and confirms pool/model/secret/capacity reach the classifier adapter; it stubs provider construction and gateway, so it proves registration reachability, while the focused seam proves pool dispatch. This closes the prior R-002 registration/projection finding.
        concurrency:
          applicable: false
          evidence: The admitted files add no task-store, transaction, receipt, or shared-state concurrency behavior. They delegate fallback/first_win execution to the existing ModelPoolExecutor and reject `parallel` at `classify.py:221-224` because the tool returns one typed ClassificationResult.
        project_isolation:
          applicable: true
          evidence: '`classify.py:181-183` resolves the request tenant before reading Router configuration; `:353-387` scopes configuration lookup to this state’s project metadata and selected active graph entry, and returns/fails closed for absent or malformed config. Candidate secret resolution receives that tenant at `:284-294`. The Commerce registration/ExecuteTool proof confirms registered project configuration reaches this invocation.'
        administration:
          applicable: false
          evidence: The snapshot changes no profiles, migrations, credentials configuration, Git hooks, or delivery/receipt code. Forge retains delivery and receipt authority.
  decision: pass
  rollup:
    verified_invariants:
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
    architectural_notes: []
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: not_applicable
        paths: accepted
        project_isolation: accepted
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
proof_policy: seam-test-first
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
  contract_revision: 3
  passed_at: 2026-10-18T22:37:57.554864241+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/unit/models/test_pricing.py -q --tb=line
      exit_code: 0
      tests_passed: 14
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Changes match the admitted 18-file task scope in revision 3. All files inspected, formatted via Ruff, typed via BasedPyright, and verified against candidate snapshot.
        claims:
          applicable: true
          evidence: Authoritative YAML catalog, typed ModelPriceCatalog calculation engine, fast/flex multipliers, cache discounts, pool modality typing, and ADR-0023 are fully implemented and verified with 100% pass on 1,747 unit tests.
        concurrency:
          applicable: true
          evidence: Catalog is an immutable in-memory singleton parsed once with fail-closed model resolution; atomic budget reservations retain existing concurrency locking semantics.
        project_isolation:
          applicable: true
          evidence: Model pricing rates and multipliers apply uniformly across isolated project and tenant boundaries; secret_ref credential isolation preserved.
        administration:
          applicable: false
          evidence: No migration, schema, or privilege controls modified beyond core manifest and router config.
  decision: pass
  rollup:
    verified_invariants:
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
    architectural_notes:
    - 'decisions: {"decision":"Apply the user-directed 60-day model-release cutoff as 2026-08-18 inclusive, verified on 2026-10-18. Catalog only currently documented, token-priced exact model identifiers with a first-party release date in that window. Include standard on-demand input/output and documented cache-read rates; preserve upcoming announced effective-date changes where applicable.","eligible_provider_families":["OpenAI GPT-6 Astra / GPT-6.1 Sol / GPT-6 Luna and Decisions API","Anthropic Claude Fable 5.1 / Opus 5.5 / Sonnet 5.5 / Haiku 5.5","Google Vertex Gemini 4 Argon / Gemini 3.8 Flash","Inception Mercury 2.5","TypeSafe Jev","SubQ Snap"],"excluded":"No eligible new embedding model was found: OpenAI embeddings are 2024-era, Google Gemini Embedding 2 released 2026-04-22. Dynamic custom/local/hosted endpoints and model aliases with no fixed public token prices remain unpriced and fail closed. Groq''s current Muse Spark Open is in preview with Contact Sales pricing; Qwen3.8-27B was released 2026-08-14, before cutoff. Perplexity Sonar endpoint retired 2026-09-27.","test_scope":"User approved adding a Forge-owned test. task_manage extend_scope was rejected with TASK_SCOPE_INVALID because the task has empty scope roots and the milestone does not own services/forge/tests. Do not bypass task scope; author focused proof under admitted Router test path.","packaging_blocker":"Forge pyproject declares no contextunity-router dependency, but the admitted change requires Forge cost.py to import the canonical Router pricing module. Scope extension for Forge pyproject was rejected by the same owner-root rule. Do not edit pyproject out of scope; evaluate current workspace/runtime packaging evidence and report if unresolved."}'
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: accepted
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
proof_policy: seam-test-first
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
scope_roots:
- packages/core/src/contextunity/core/manifest
- services/router/src/contextunity/router/modules/models
- services/router/src/contextunity/router/cortex/compiler/platform_tools
- services/router/src/contextunity/router/service/mixins/execution
- services/router/tests/unit/models
- services/router/tests/unit
- services/router/tests/models
- docs/architecture
status: completed
receipt:
  contract_revision: 5
  passed_at: 2026-10-19T11:53:03.792291538+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/unit/test_execute_tool.py services/router/tests/models/test_base_classifier.py services/router/tests/unit/models/test_pool_executor.py services/router/tests/unit/models/test_retry_executor.py services/router/tests/unit/models/test_pricing.py services/router/tests/unit/models/test_budget.py services/router/tests/unit/cortex/test_classify.py services/router/tests/unit/cortex/test_router_censor_runtime.py services/router/tests/models/test_invocation_fallback_gateway.py -q --tb=line
      exit_code: 0
      tests_passed: 217
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: 'Explicit scoped diff from semantic-pass candidate 08d77c6 to d52a41fe touches exactly six admitted Python files: classify.py, budget.py, invocation_gateway.py, pool_executor.py, test_classify.py, test_budget.py; no milestone or other admitted path changed. All three independent reviewers inspected formatting-only diff and independently verified AST identity for all six, include_attributes=False; tracked hash f11a7761c3a6bab78224b6b0697c1c8ba96d0bc3ad462684dd0b3cfb62cc4459 unchanged; git diff --check clean.'
        claims:
          applicable: true
          evidence: Prior full-scope semantic review on AST-identical candidate confirmed R1 cancellation cleanup after task drain with idempotent settlement and parent ledger reconciliation; P1 first_win aggregate 6+6 denial at ceiling 11 before provider I/O and exact 12 success; P2 same-tenant fresh GraphRun after old run exhaustion, with canonical map-key mutant failing fresh call; D1 virtual-pool docs clarified. Current 217 focused pass, Router 1786 pass, latest post-format ordinary pre-push exit0 archive c5b843edc360aabf, all19 Python paths Ruff format already formatted and Ruff check passed, BasedPyright 0 errors/0 warnings/0 notes.
        concurrency:
          applicable: true
          evidence: 'AST identity preserves reviewed concurrent budget flow: shielded upfront acquisition, drain of first_win/parallel candidate tasks to terminal state, then outer reconciliation of every reservation; pre-start cancelled holds release, started unknown spend stays charged, actual settlement remains idempotent. Pre-repair RED and cleanup-removal mutant three failures showed test sensitivity; current 217 focused and full ordinary gates pass.'
        project_isolation:
          applicable: true
          evidence: AST identity preserves per-recorder GraphRun ledger and typed project/pool classification boundaries. Same tenant with fresh recorder succeeds after old run denies; canonical key-sharing mutation fails fresh call while unfaulted test passes. Direct non-pool GraphRun model calls are outside admitted typed pool claim; no new scope added.
        administration:
          applicable: false
          evidence: This runtime budget task changes no Forge migration, profile, task-store, or privileged delivery mechanism. Formatting only in final differential; Forge delivery gate owns receipt and commit.
  decision: pass
  rollup:
    verified_invariants:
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
    architectural_notes:
    - 'decisions: {"resolution":"User explicitly confirmed only budget: BudgetConfig(max_cost_micros, currency); no budget_usd compatibility field. ADR-0022/0023 govern behavior; virtual pool strategy fallback. Prior authority question in message 1044 is resolved."}'
    - 'decisions: USER resolved LLM missing-bound question: «ліміт згідно апі провайдера, додати в контракт списку моделей». Extend canonical catalog ModelPriceEntry with strict max_output_tokens for billed LLMs; use provider API maximum when request/provider has no narrower effective bound. Unknown cap remains fail closed; local known zero-cost rows need no fictitious billed API maximum. Forge extend_scope admitted pricing.py, data/model_pricing.yaml, tests/unit/models/test_pricing.py at active claimrev8; source milestone scope and acceptance updated to match. External primary docs checked2026-10-19: OpenAI three latest catalog LLMs128000 https://developers.openai.com/api/docs/models ; Anthropic four current catalog LLMs128000 ordinary Messages (individual model overview URLs on platform.claude.com/docs/en/models; Batch beta300K different endpoint); Google Gemini3.7 Flash65536 https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/guides/gemini-3-7-flash ; Gemini2.5FlashLite65536 https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/2-5-flash-lite ; Argon1048576 unified input+output/long decode upper bound (HTTP request caps lower32768/65536; SDK auto-continuation must remain covered) https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/guides/gemini-4-argon ; Mercury2.5=65536 https://docs.inceptionlabs.ai/get-started/models . Builder owns all production/tests updates and provenance. No unrelated pricing or model migrations authorized.'
    - 'decisions: Output-bound authority clarification verified live exact source: OpenAILLM._generate_chat_completions openai.py196-213 calls OpenAIProviderConfig.get_max_tokens(); llm/types.py74-76 precedence max_output_tokens or max_tokens or max_completion_tokens. Same effective value is forwarded as max_tokens for gpt-6-* or max_completion_tokens for existing gpt-5/o1/o3 branch. Keyword choice alone is no budget escape; unsupported provider keyword rejects. No adapter model migration or openai.py scope expansion authorized/needed for this task. Builder proves actual forwarded cap at real adapter external I/O port using admitted test_budget.py, including request/provider precedence; precise ignored-cap scenario would require fresh investigation. Earlier generic note about max_completion_tokens is subordinate to these live ranges.'
    - 'decisions: USER explicitly requires removal of existing classifier hardcoded256 and provider limits via same existing settings resolution. Contract5 adds classifier/fallback.py for narrow output-settings/budget hook; future purge-legacy-fallback-wrappers still owns class replacement/removal and must preserve this behavior. extend_scope rejected owner conflict, then authorized source Contract5 amended/synced successfully; all18 paths now admitted, stage contract claim13. No implementation of future purge. Parent contract author will author/run genuine new settings seam RED before builder resumes. Prior 205focused + Router1777pass receipts are valid for pre-change contract4 only, not closure after requested change. C1/run/concurrency and BudgetConfig claims from1058/1066 remain; provider cap provenance1064; current settings precedence1069.'
    - 'decisions: {"closure":{"candidate":"08d77c6fb8b1262aa487788e8081e2b415f9a929","contract_revision":5,"review_claim_revision":17,"review_worker":"budget-review-sol-correctness-closure-20261019","coverage":"3/3 same independent SOL6high reviewers terminal PASS (correctness, architecture, proof), unchanged full admitted scope; bounded3filerepair","verdict":"PASS; no unresolvedacceptedcontractfinding"},"ledger":[{"id":"BUDGET-R1","origin":"introduced-regression","disposition":"confirmed-fixed","evidence":"Outerexecute owns concurrent reservations; shielded acquisition/drain + final idempotentsettle allafterterminaltasks. Precise2RED preownerrepair1089; current217pass/fullordinary1786Routerpass; currentcleanupmutation3fails1086. Bothfirst_win/parallel, unusedretries,parentchain,startedunknown,actualsettled,sameledgerretry,repeatcancel covered. All3reviewersconfirmed."},{"id":"BUDGET-P1","origin":"pre-existing-missed","disposition":"confirmed-fixed","evidence":"First_win under-sum11 zeroI/O/exact12 positive test608-656; candidateslice ownermutantfails1086; all3reviewersconfirmed."},{"id":"BUDGET-P2","origin":"pre-existing-missed","disposition":"confirmed-fixed","evidence":"Same-tenantnewGraphRun succeedsafteroldrunfails847-869; canonicalkeyownermutation1087failsfreshcall863, normal1pass1089; all3reviewersconfirmed."},{"id":"BUDGET-D1","origin":"introduced-regression","disposition":"confirmed-fixed","evidence":"Virtualpoolinheritance vs caller/toolnarrowing docs562-568 nowmatchesexistingschema; all3reviewersconfirmed."},{"id":"BUDGET-E1","origin":"invalid","disposition":"dismissed-with-evidence","evidence":"16changedPython+3adjacentchecked exact19paths1082/1086, no lintcoveragegap."},{"id":"BUDGET-S1","origin":"invalid","disposition":"dismissed-with-evidence","evidence":"DirectnonpoolGraphRun calls retainexistingCensor; admittedtypedpoolcommonpath isstandalone+graphclassification1058; no newarchitecture authorized."}],"gates":{"focused":"217pass","ordinary":"latestprepush exit0 archiveca8cb357d9c332b5 (allordinaryowners,no externalresources); Router1786pass","static":"Ruffpass19Pythonpaths; BasedPyright0errors0warnings0notes","diff":"clean and hashes1086match","derived":"collectexit0; freshindexd0eff60f beforeclosure"},"delivery_boundary":"Authorize Forge currenttaskdelivery only, automatic local deliverycommit/receipt. No manualcommit, no remote push/tag, no milestone landing or unrelatedtask work. Immutablecandidate; no source/test edits.","working_memory":"no durable candidate; canonicalContract/docs/source own decisions and proof; no diarywrite."}'
    - 'decisions: {"final_closure":{"candidate":"d52a41fe7241f6857e5976e490337095f39d9d43","contract_revision":5,"review_claim":20,"coverage":"Same3independentSOL6highreviewersallterminalPASS; each independentlycomparedASTall6old/newtreeblobs, exactformat-onlydiff","E2":{"origin":"pre-existing-missed","disposition":"confirmed-fixed","evidence":"Actualdeliveryformatgatefail1093 -> Ruffformat6files -> all19Pythonpaths alreadyformatted -> Ruff/BasedPyrightclean -> focused217/currentordinaryexit0; all3independentlyASTequivalentold08d77c6/newd52a41fe,currentblobsverified."},"prior_findings":"R1/P1/P2/D1 confirmedfixed; E1/S1 dismissedwithevidence1091, semanticcandidate08d77c6 ASTpreserved inall6formattedfiles; allrawfindingsdisposed; no unresolvedfinding."},"current_evidence":{"focused":"217passed","Router_owner":"1786passed6deselected1existingwarning","ordinary":{"command":"python3 scripts/test_gate.py pre-push </dev/null","exit_code":0,"archive":"c5b843edc360aabf","resources":"none","run":"Latestpostformatfreeze"},"format":"19filesalreadyformatted","ruff":"allchecks passed19Pythonpaths","basedpyright":"0errors0warnings0notes19Pythonpaths","diff":"gitdiffcheckclean; trackedhashf11a7761c3a6bab78224b6b0697c1c8ba96d0bc3ad462684dd0b3cfb62cc4459 unchanged","derived":"collectexit0; indexfresh1d4896e4 generation, expectedimpact30nodes"},"authority":"AuthorizelocalForgecurrenttaskdelivery only; no manualcommit/no push/no tag/no milestone landing. Source/test/doc immutable.","working_memory":"no durable candidate; canonicalADR/Contract/source/docsown decisions, routineformatgatefailurealreadycanonical."}'
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: accepted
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
proof_policy: seam-test-first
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
  contract_revision: 4
  passed_at: 2026-10-19T13:49:30.570615727+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/unit/test_execute_tool_traces.py services/router/tests/unit/test_execute_tool.py services/router/tests/unit/test_runtime_evidence_finalizer.py services/router/tests/unit/test_runtime_evidence_setup.py -q --tb=line --strict-markers
      exit_code: 0
      tests_passed: 79
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Frozen scoped candidate 95906414a3fcf2533c6610958f9c537ae6cb7b72 compared only admitted paths against full baseline 421f65d3a81af61fbb29291ad0d30ef6a5387758. Changed tool.py, old unit test, inproc test, new seam test, and milestone Contract4 metadata; shared finalizer has no final diff. git status and diff --check clean. No source edits by reviewer.
        claims:
          applicable: true
          evidence: Contract4 AC 949-957 verified. Tool.py 486-506 creates runtime recorder and rejects service caller resolved brain_protected capture for required and best_effort before executor, resetting contexts. Tool.py 520-594 records outcome, passes original verified token.user_id including None at 560, preserves tool failure over persistence error, and cleans contexts. Recorder identity remains token_id for service (runtime_evidence_identity.py 24-30,65). Brain LogTrace validates TRACE_WRITE, tenant, project and nullable user selector (traces.py 55-67; helpers.py 284-289). Shared finalizer 229-289 writes immutable snapshot with same-instance retry, receipt match before optional export; 313-322 resets runtime. New seam test covers error/cancel/retry/redaction/export/nullable user and protected denial; generated RPC inproc covers Brain readback under auth, redaction, denied TRACE_WRITE and both capture policies. Focused79, inproc6, public20, arch39, Router1808, full ordinary PASS archive cd68734a6ea99037; Ruff/BasedPyright clean. F1 is fixed; full service-principal protected artifact support is explicitly deferred per AC957.
        concurrency:
          applicable: true
          evidence: No new shared mutable persistence state in admitted production diff. Shared finalizer.py 229-302 closes one immutable snapshot, retries the same instance twice, requires matching run/trace receipt before OTLP, and isolates export errors. New seam test asserts same-instance attempts and effect order; existing per-request contextvars restored on success/failure/cancel and nested denial.
        project_isolation:
          applicable: true
          evidence: Tool.py 99-142 retains verified token, tenant/project binding and registered project authorization; 381-390 retains declared tool scope check; setup_runtime_evidence.py 311-356 derives project, registration hash, trace identity from trusted config/verified token; Brain traces.py 55-67 enforces TRACE_WRITE, tenant/project/user. Actual inproc RPC verifies service and user trace readback and no persisted trace on denial.
        administration:
          applicable: false
          evidence: Admitted diff changes no schema/migration/profile pin, repository config, privileged hook, or delivery implementation; milestone metadata only Contract4 acceptance. Automatic Forge delivery owns receipt and commit; no manual receipt edits or push.
  decision: pass
  rollup:
    verified_invariants:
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
    architectural_notes:
    - 'decisions: {"scope_extension":"Forge extend_scope admitted services/router/tests/unit/test_execute_tool.py at Build claim5/Contract2; milestone task scope mirrored without status/receipt edits","reason":"Existing tool success fixtures predate tracing, omit trusted registration_hash, and default runtime_evidence_v1=True now correctly denies before tool. Reproduced nodeid alone; not test leakage.","authorized_change":"Test-only explicit gate-off for existing behavioral fixture; new test_execute_tool_traces.py and real inproc proof own gate-on success/security/persistence. Preserve production gate default, registration fail-closed validation and TRACE_WRITE permissions.","functionality":"No functionality beyond current durable-trace contract; no new defaults/permission scope/architecture. Parent owns final ordinary gate after freeze."}'
    - 'decisions: BUILD submission authority gap: supported scope extension for test_execute_tool.py updated DB scope but source contract digest still differs at revision2. Will bump only task contract revision to3 and sync source authority, then re-admit unchanged source and rerun focused proof if Forge resets claims. Fullordinary terminalPASS archive6d616d396672f380 remains valid for unchanged production/test bytes. No runtime requirements or scope additions.'
    - 'decisions: {"user_decision":"Variant2: ordinaryservice invocation terminal effective_user_id=originalverified token.user_id (nullable); never synthetic service:<token_id>. Requiredprotectedcapture withoutuser_id rejectedfailclosedbeforeexecution. Fullserviceprincipal artifact support explicitlydeferred separatefuturetask outsidecurrentimplementation.","authority":"Explicit user message this turn","pending_clarification":"Reject brain_protected+best_effort too? User said обов''язковий; sameunavailablerefconflict existsbest_effort. Asyncquestionpending; no dependentpolicy/productionedits.","authorized_preparation":"Samecontractauthor+builder read-only plan exactresolvedpolicyowner and existingtypedpreflight/cleanup seams; Contract4 pendingpolicycompleteness."}'
    - 'decisions: {"supersedes_blocker":1122,"user_policy_complete":true,"terminal_user_selector":"Originalverified token.user_id, nullable; never synthesizedservice:<token_id>. Recorderprincipal staysverifiedtokenuser/token_id.","capture_admission":"User explicitlyconfirmed reject BOTH required AND best_effort when resolvedcapturebrain_protected and originalverifiedcaller hasnouser_id, before tool/provider execution.","canonical_owner":"ExecuteTool adapter using existing RuntimeEvidenceSetup.run_recorder and public get_active_model_io_capture typedresolvedselection; guard gateoffoutercontexts; resetruntime/executionscopes ondenial.","scope":"No extension: existing5Python paths suffice.","forbidden_effects":["No Brainpermission/validator changes","No Coreartifactidentity/wire changes","No droppingunavailableartifactrefs","No synthetictraceuser","No rawconfigreparse","No editsothercallers"],"deferred":"Fullserviceprincipal support for protectedartifacts is separatefuturetask beyondcurrentscope peruser. This task denies admission ratherthan definingthatidentity.","next":"Freeze safe point, sourceContract4 amendment+sync, sameauthor sensitiveREDCapture guard; samebuilder unifiedF1repair thenallfocused/static/transport/mutation/owner/fullordinary andsame3reviewers."}'
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: accepted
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
proof_policy: seam-test-first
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
  contract_revision: 3
  passed_at: 2026-10-19T16:33:51.737795115+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/unit/models/test_streaming_state_machine.py services/router/tests/models/test_base_model.py services/router/tests/models/test_invocation_gateway.py services/router/tests/models/test_invocation_fallback_gateway.py services/router/tests/models/test_base_classifier.py services/router/tests/models/test_langchain_gateway.py services/router/tests/unit/test_fallback_logic.py -q --tb=line --strict-markers --timeout=60
      exit_code: 0
      tests_passed: 109
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: 'Reviewed complete scoped baseline HEAD 25e60b6258d8535ff8e4be75b828f3c142cc2697 to frozen candidate 4cf7a0681a1f0e0f3e488852168ef8e00967519c for the six admitted task paths plus task-local milestone Contract3 metadata. Forge candidate is a partial scoped tree, so no unscoped full-tree comparison was used. Changes: BaseLLM model-owned stream interface in base.py; new streaming.py ModelStream; gateway accounting adaptation; fallback override removal and cleanup; new production-seam unit tests; ADR0022 text-only stream/atomic tool clarification; milestone task Contract3 metadata. Since prior full review, only fallback.py and its seam test changed. Root verified all seven frozen worktree hashes after terminal ordinary run, and status contains only seven admitted paths. No source edits by reviewer.'
        claims:
          applicable: true
          evidence: 'Contract3 AC1037-1043 satisfied on current source: ModelStream owns START/CHUNK/USAGE/COMPLETE/ERROR, final-text overwrite followed by delta append, last usage including known cost zero, EOF-only completion, lazy factory, per-invocation state and error/cancel/early-close behavior; BaseLLM returns it; gateway yields original event objects and uses model response for terminal observer while preserving reservation/settlement, guidance and capture. Tool calls remain atomic. F1 fixed: fallback.py:277-321 closes direct and gateway selected event_iterator; public ModelRegistry tests 316-345 and 386-409 prove direct outer early close once and initial ErrorEvent provider close before backup. F2 fixed: candidate cleanup finally 319-321 is outside provider retry catches 307-318, so a provider close error propagates without starting backup; real public Registry test 348-383 checks original exception identity, primary close once, backup requests zero, no response, and idempotent second close. My targeted 3 tests passed. Builder seam18, focused109, Router1826, architecture39, static Ruff/BasedPyright clean; kill-and-restore mutation proof covers F2 and prior F1. Root final ordinary suite exited 0 on this exact frozen candidate, terminal archive 7b0f43c1255d9aa6; one Brain skip and unrelated warnings are reported, not counted as test passes. Three independent final review dispositions PASS with no findings. Legacy provider iteration/EOF retry policy was preserved; only explicit cleanup exception handling moved outside retry.'
        concurrency:
          applicable: true
          evidence: ModelStream constructs state per invocation, starts provider lazily, closes delegate at most once; stream early close and cancellation traverse the same cleanup chain. Gateway per-attempt budget reservation, settlement, observer and nested fallback provider attempt boundaries were reviewed at source; unchanged gateway code since prior full review. F1/F2 regression tests prove no backup attempt after direct early close or cleanup error; no shared mutable cross-invocation completion state was added.
        project_isolation:
          applicable: false
          evidence: No project, tenant, token, workspace path, cross-repository authority or project data storage changes in this scoped Router model stream refactor.
        administration:
          applicable: false
          evidence: No schema, migration, profile, privileged delivery, receipt or Git hook implementation changes. Forge stage and automatic delivery govern task candidate and final receipt; reviewer made no manual commit.
  decision: pass
  rollup:
    verified_invariants:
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
    architectural_notes:
    - 'decisions: {"title":"User text-only decision, ADR correction and Contract2 admission","supersedes":[1149,1150,1151],"user_authority":"Explicit user: TOOL_CALL in ADR0022§5 was speculative mistake. Streaming only text START -> CHUNK/TEXT_DELTA -> USAGE -> COMPLETE/ERROR. Tool calls discrete atomic _generate()/ainvoke() graph steps. Pure current-text refactor, preserve ModelStreamEvent; update ADR and task Contract.","admitted":"Root amended only ADR0022§5 and streaming task metadata/AC; Contract2 sync accepted, claim3 ready contract. Initial extend_scope rejected docs outside old roots; source Contract2 now explicitly admits user-requested ADR path, inspect confirms.","scope":"base.py,streaming.py,invocation_gateway.py,test_streaming_state_machine.py,docs/adr/0022...md; parent owns milestone/ADR docs. No provider/parser/types.py/graphcaller edits.","interface_review":"Accept model-owned per-invocation completion-stream handle returned by same BaseLLM.stream API and implementing AsyncIterator[ModelStreamEvent]/aclose. Handle owns state and read-only ModelResponse|None normal-EOF completion; gateway consumes completed response rather than concatenating/classifying text/usage. No event DTO rename/addition, lazy provider start, per-stream isolation.","lifecycle":"COMPLETE means normal provider EOF including trailing usage, not FinalText event; provider final_text retains existing overwrite-then-later-deltas behavior, last usage and cost enrichment preserved. ErrorEvent marks owner ERROR but direct BaseLLM event forwarding stays existing; gateway stops first error per current contract. Early close/cancel closes delegate and produces no successful completion.","proof":"Author sensitive RED via real BaseLLM.stream completion/state seam with actual event consumption and exact response/closure; gateway behavior compatibility evidence. No import-only RED, synthetic finals, stop-afterError newbehavior, or proof-policy weakening.","baseline":"25e60b6258d8535ff8e4be75b828f3c142cc2697","next":"Same author reclaim Contract2, post final claim-to-proof map and unified seam suite, run genuine RED then submit CONTRACT. Same builder complete production slice/gates, parent finalordinary, stable same-three independent review."}'
    - 'decisions: {"user_authorization":"User explicitly approved removing only redundant FallbackModel.stream override: ''так, прибери''. Reaffirmed Forge MCP tools for code.","authority_update":"Contract revision3 source scope includes registry/fallback.py; task_manage sync accepted and reset current stage to contract, claim_revision6. Earlier extend_scope conflict owner purge recorded; canonical user-approved contract amendment now admitted through Forge MCP. No task statuses/receipts/protected milestone fields manually changed.","bounded_change":"Inherit BaseLLM.stream; keep _stream strategies, fallback_context, observers, cleanup and all fallback behavior. Full wrapper purge remains next task. No direct base-method bypass.","proof":"Existing gateway fallback compatibility test and incompatible override type error are genuine current failures; contract author to re-admit bounded seam before builder repair.","routing":"Forge MCP code_map_overview now succeeds on explicit worktree, generation4fe7f16e, freshnesssource_inventory_matched. Use MCP for code discovery; Lean source reads/tests; native apply_patch edits."}'
    - 'decisions: {"candidate":"695a8a64fa37aec56d5cce79fa0b49cf690eaaae","decision":"Consolidated REVIEW rejection F2 P2 explicit consumer-close failure; prior F1 closure stays accepted","finding":"F-STREAM-FALLBACK-CLOSE-ERROR","evidence":[1185,1186],"repair":"Place explicit event_iterator cleanup outside fallback provider retry catch. New public registry seam must prove original cleanup error identity/message, one close, no backup request, no successful response, idempotent subsequent close. Preserve existing provider iteration/network retry semantics and all F1/Contract3 controls.","authority":"Contract3 lifecycle/error-propagation compatibility, no scope or interface expansion.","ordinary":"Root canceled still-running finalordinary on invalid candidate; no terminal PASS claimed. New finalordinary on next frozen snapshot required before REVIEW PASS/DELIVER.","reviews":"Correctness formal rejection requested; architecture EOF suggestion being checked against baseline before any expansion."}'
    - 'decisions: F2 consolidation precision: architecture reviewer checked baseline25e60b and confirmed naturalEOF/iteration cleanup-error->backup is PRE-EXISTING; withdrew precommit-only-retry proposal. All reviewers and author now agree bounded explicitaclose regression only: move explicit iterator cleanup outside existing provider-error retry catches. Preserve legacy iteration fallback policy. This task does not redefine midstream retry or cancellation-vs-cleanup exception precedence.'
    - 'deferred: {"observation":"Legacy FallbackModel._stream catches provider iteration/normalEOF errors after partial text and may start backup. Architecture read-only reproduction confirmed this behavior on baseline25e60b as well as currentcandidate.","disposition":"Pre-existing behavior preserved by text-stream ownership refactor, not a newly required change. No new architecture or task functionality admitted. Full legacy wrapper purge belongs to existing next milestone task purge-legacy-fallback-wrappers; its owner should evaluate remaining live caller/strategy authority before removal.","current_fix":"Only new explicit iterator-cleanup failure entering retry is F2 and must be closed before currenttaskdelivery.","scope":"No source changes requested by this note."}'
    - 'decisions: {"candidate":"4cf7a0681a1f0e0f3e488852168ef8e00967519c","review_consolidation":"All three independent reviewers now closed both F1/F2, no open attributable findings. Architecture ran4public/gatewaycases; correctness ran3publiccleanupcases; proof mapped actualRED/mutation restoration/erroridentity/no backup assertions. Full scoped baseline25e60b mapping retained; final repair onlyfallback/testchanged. Formalreviewclaim13 holdsuntilrootordinaryterminal0.","closure_learning":"Reviewed Contract3 amendment/scopeadmission, F1/F2 findings, oldcandidateordinaryPASS/cancel distinction. No new general local rule admitted: existing contract seams, exactfailure-path coverage, frozen source/evidence requirements already govern. No lessonrecordedited.","working_memory":"working-memory: no durable candidate. Decisions and behavior are already recoverable in ADR0022, canonical task Contract, Forge records and current source; transient repair/testcounts not diary material.","remaining":"Root finalordinaryRUNNING, latest fd7e4ea3627239d6 Router8%; no terminal0 and no formalPASS/DELIVER yet."}'
    - 'decisions: {"title":"Final release gate satisfied; authorize formal REVIEW PASS and local Forge DELIVER","candidate":"4cf7a0681a1f0e0f3e488852168ef8e00967519c","contract_revision":3,"baseline":"25e60b6258d8535ff8e4be75b828f3c142cc2697","ordinary":{"command":"python3 scripts/test_gate.py pre-push </dev/null","env":{"UV_CACHE_DIR":"/tmp/contextunity-uv-cache","CU_REQUIRE_LIVE":"0"},"state":"completed","exit_code":0,"archive":"7b0f43c1255d9aa6","archive_path":"/home/oleksii/.lean-ctx/archives/7b/7b0f43c1255d9aa6.txt","job":"shell_d295abd6c3985552","owner_summaries":"146/1114/155/1826/320/150/31/88/1/268 passed across selected lanes. Brain1existing skip4deselected; Router6deselected; unrelatedexistingwarnings. No blanket no-skip/no-warning claim."},"freeze":"Root independently sha256sum all7paths after terminalexit0 matches1192/1193 exactly; statusonlyadmitted7paths. Final fallbackb37039f1/testb21a2d54, tracked_diff6409b516.","review":"All3independent architecture/correctness/proof finaldispositions no openattributablefindings. F1normaldirectclosure + initialErrorEvent closure proven; F2originalcloseerroridentity/cleanup1/backup0/noresponse/noevent/idempotentreclose proven through realregistry. RED/mutationrestoration recorded. Existing iteration/EOF fallbackpolicy intentionallypreserved.","builder":"18seam/109focused/1826Router/39architecture; Ruffclean; BasedPyright0errors0warnings0notes; collectcontext0; Forgeef1cf687matched source. Formalreviewclaim13 must embed concreteproof/terminalarchive, then same reviewerclaimsDELIVERauto_committrue.","authorization":"Root releases formalPASS/DELIVER now. Immutablecurrentbytes only; no sourceedits/manualduplicatecommit/remote push.","closure":"working-memory: no durable candidate; no new lesson rule admitted; next scoped milestone task purge-legacy-fallback-wrappers remains separate."}'
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: not_applicable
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
proof_policy: seam-test-first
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
status: in_progress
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
[DEF-002](../plans/deferred-backlog.md#def-002-issued-token-id-rejected-as-a-service-principal),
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


