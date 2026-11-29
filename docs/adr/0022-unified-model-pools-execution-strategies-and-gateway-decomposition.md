---
title: "ADR-0022: Layered Model Execution Pipeline, Modality-Agnostic Pools, and Dynamic Strategies"
doc_type: adr
status: accepted
date: 2026-10-18
---

# ADR-0022: Layered Model Execution Pipeline, Modality-Agnostic Pools, and Dynamic Strategies

## Context

Prior versions of ContextRouter tightly coupled model invocation, candidate failover, retry mechanics, streaming protocols, budget evaluation, and prompt transformation within a single monolithic invocation gateway. This created several fundamental architectural flaws:

1. **Coupled Execution and Transport Concerns**: Low-level protocol mechanics (SSE event streaming, chunk buffering, HTTP error translation) were interleaved with high-level orchestration (candidate failover, retry loops, budget preflight).
2. **Modality-Fragmented Fallbacks**: Fallback execution was restricted to generative LLMs via rigid wrappers. Discrete decision classifiers and embedding models could not participate in unified candidate pools or concurrent racing alongside generative models.
3. **Deterministic Herd Effects**: Retry loops relied on deterministic backoff without jitter, causing thundering herd problems and cascading failures under upstream provider rate limits (HTTP 429).
4. **Prompt Bloat on Discrete Operations**: System instructions and agentic ethos policies were unconditionally appended to prompts, increasing token consumption and latency on latency-critical discrete tools (e.g. SKU matching).
5. **Streaming State Machine Misplacement**: The invocation gateway tracked chunk-level streaming buffers and terminal SSE state transitions, coupling orchestration logic to provider transport protocols.

---

## Decision

### 1. Layered Model Execution Architecture

Router establishes a strictly layered model execution pipeline where each stage encapsulates a single architectural responsibility:

```text
┌─────────────────────────────────────────────────────────────────┐
│                    ModelInvocationGateway                       │
│  (Ingress Facade: Top-Level Request Validation, Budget Reserve, │
│            Candidate Coordination & Terminal Telemetry)         │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                  AgenticGuidanceInterceptor                     │
│    (Context-Aware Ethos Injection Driven by InvocationOrigin)   │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                      ModelPoolExecutor                          │
│   (Modality-Agnostic Strategies: fallback, first_win, parallel) │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                        RetryExecutor                            │
│     (Transient Fault Classification & Jittered Backoff)         │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                        BudgetManager                            │
│    (3-Level Budget Hierarchy, Preflight Evaluation & Settle)    │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                 BaseModel (BaseLLM / BaseClassifier)            │
│ (Transport Attempt Boundary & Provider Streaming State Machine) │
└─────────────────────────────────────────────────────────────────┘
```

> [!IMPORTANT]
> - INV-GATEWAY-NO-RETRY-LOOPS: [`ModelInvocationGateway`](../../services/router/src/contextunity/router/modules/models/invocation_gateway.py) serves as the outer public facade (request validation, budget reservation, logical provenance) and delegates all retry and fallback mechanics to [`RetryExecutor`](../../services/router/src/contextunity/router/modules/models/retry_executor.py) and [`ModelPoolExecutor`](../../services/router/src/contextunity/router/modules/models/pool_executor.py); direct, nested, or duplicate retry loops inside `ModelInvocationGateway` are prohibited.

  Within the pipeline, each attempt delegates to the inner single-attempt Transport Boundary (`BaseModel` / provider driver), ensuring isolated per-attempt timeout, transport error classification, and accurate settlement accounting.

### 2. Modality-Agnostic Model Pools and Execution Strategies

Model pools (`router.config.model_pools`) are first-class, modality-agnostic entities capable of executing candidates across `BaseLLM`, `BaseClassifier`, and `BaseEmbeddings`:

- **Manifest Model Pool Strategies**:
  The project manifest schema (`packages/core/src/contextunity/core/manifest/router.py`) strictly admits three user-facing pool strategies:
  1. `strategy: fallback` (Sequential Resilient Fallover): Candidates are evaluated in declared sequence. Transition to the next candidate occurs *only* upon exhausting retries on transient, retryable errors (HTTP 429, 5xx, timeouts). Fatal non-retryable errors (400, budget exceeded, schema failure, authentication denial) terminate immediately fail-closed.
  2. `strategy: first_win` (Concurrent Race): Dispatches all candidate models concurrently. Winner commitment occurs on the *first valid, validated response*; all remaining pending tasks are immediately cancelled and drained (`task.cancel()`). If an individual candidate encounters an error, the race continues awaiting remaining candidates until all fail or a valid result is achieved.
  3. `strategy: parallel` (Consensus / Voting / Auditing): Concurrently executes all candidates via `asyncio.gather(..., return_exceptions=True)`. Returns a typed map of all candidate results keyed by candidate identity (`{candidate_alias: result_or_error}`) for multi-model consensus, voting arbitration, or auditing.

> [!IMPORTANT]
> - INV-VIRTUAL-POOL-COMPILATION: Standalone tools declared in project manifests (`router.tools.<tool_id>`) that bind directly to a single model (`model`, `model_secret_ref`) without an explicit pool reference compile via [`compile_virtual_model_pool`](../../services/router/src/contextunity/router/cortex/compiler/model_pools.py) into an implicit single-candidate virtual pool (`__virtual__/<tool_id>`) using the `fallback` strategy; manifest validation exercises compilation for declaration checks and discards the result, while execution-time virtual pool state is carried strictly at the [`ExecuteTool`](../../services/router/src/contextunity/router/service/mixins/execution/tool.py) ingress boundary and never retrofitted into internal Cortex graph nodes.

  The virtual pool derives its modality `type` from the declared model's catalog entry (`catalog_entry.model_type`). A single candidate evaluated under `fallback` executes through standard retry and budget boundaries uniformly without requiring any separate or ad-hoc "direct" execution mode.
  - **Strict Architectural Boundary**: Virtual pools (`__virtual__/<tool_id>`) exist *strictly and exclusively* for standalone tools invoked through the `ExecuteTool` RPC. They do NOT apply to, and must not be retrofitted into, internal Cortex graph nodes, graph node executors (`generate`, `summarize`), transformers (`ner`, `keyphrases`), or RLM workflows, which already execute compiled graph pipelines and manage model resolution directly.

- **Pool Preservation Invariant across Standalone Tools**:
  When a standalone tool (`router.tools.<tool_id>`) binds to a model pool (`pool: <pool_name>`), the execution seam (`ExecuteTool`, `platform:classify`) MUST preserve the candidate pool intact and forward it directly to `ModelPoolExecutor`. Ingress handlers and platform tool compilers are strictly prohibited from collapsing, truncating, or pre-selecting a single model (such as injecting `merged_config["model"] = candidates[0].model`). Dynamic runtime model overrides from the caller are admitted *only* if the requested model exists within the declared pool candidate set, and any override applies strictly to that invocation.

### 3. Resiliency and Jittered Retry Policy (`RetryExecutor`)

Retry execution is completely decoupled from model invocation:

- **Error Classification Contract**: Evaluates faults via `model.is_retryable(error)`:
  - *Transient (Retryable)*: Upstream rate limits (HTTP 429), provider outages / 5xx responses, and network timeouts. Eligible for retry according to policy.
  - *Fatal (Non-retryable)*: Bad requests (HTTP 400), authentication/authorization rejections, budget exhaustion (`ModelBudgetExceededError`), capability mismatch (`ModelCapabilityError`), and schema validation errors. Fails closed immediately without retry.
- **Exponential Backoff with Full Jitter**: Wait intervals are calculated with randomized jitter:
  $$\text{wait\_ms} = \text{random.uniform}\left(0, \min(\text{max\_backoff}, \text{initial\_backoff} \times \text{factor}^{\text{attempt}})\right)$$
  Eliminates periodic synchronization and herd effects during provider recovery.

### 4. Context-Aware Prompt Interception (`AgenticGuidanceInterceptor`)

Prompt transformation is isolated from model transport and governed strictly by caller origin (`InvocationOrigin`):

- **Selective Ethos Injection Driven by Cryptographic Origin**:
  Applicability derives strictly from the verified `InvocationOrigin` registry:
  - *Agentic Workflows* (`GRAPH_LLM_NODE`, `COMPILED_AGENT`, `DISPATCHER_AGENT`): Injects system ethos instructions (`SYSTEM_INSTRUCTIONS_AGENTIC_ETHOS`) to guide reasoning, autonomy constraints, and tool usage.
  - *Discrete Tool Invocations* (`PLATFORM_CLASSIFY`, standalone tool execution): Passes instructions completely pure without appending ethos.
- **Token Efficiency & Provenance**: Prevents prompt inflation and latency degradation on high-frequency, stateless tool calls while preserving origin signature integrity without reliance on unverified caller flags.

### 5. Encapsulated Streaming State Protocol

Text streaming lifecycle management belongs to `BaseLLM`; provider streaming adapters own SDK/SSE framing and provider-specific chunk handling:

- **Model-Owned State Machine**: Each `ModelStream` returned by `BaseLLM.stream` tracks its text stream through `START`, `CHUNK`, optional `USAGE`, and terminal `COMPLETE` / `ERROR`. Text delta events update `CHUNK` state. Text accumulation and completion data belong to the model layer.
- **Decoupled Gateway Interface**: `ModelInvocationGateway.stream` yields the existing `AsyncIterator[ModelStreamEvent]` events (`TextDeltaEvent`, `FinalTextEvent`, `UsageEvent`, `ErrorEvent`). The gateway coordinates accounting and terminal telemetry using model-owned completion data, preserving event order and provider-supplied final text.
- **Atomic Tool Execution**: LLM tool calls are discrete graph steps through `_generate` / `ainvoke`. Streaming delivers generated text tokens to the user.

### 6. Three-Level Hierarchical Economic Governance

Router enforces three distinct budget boundaries before initiating provider I/O:

- **Level 1 (Invocation Limit)**: Per-request or tool-declared `max_cost_micros` ceiling passed dynamically by the caller.
- **Level 2 (Pool and Project Ceiling)**: Declared `budget` blocks on `ModelPoolConfig` and `RouterConductorConfig` enforcing cumulative and per-invocation spend caps. Virtual pools inherit and narrow their parent pool ceiling.
- **Level 3 (Model Pricing Preflight)**: Every `BaseModel` implements `estimate_cost(request: ModelRequest) -> int` (micros). `BudgetManager` preflights the estimated cost against remaining budget before initiating network I/O; if exceeded, raises `ModelBudgetExceededError` fail-closed without provider calls.

#### 6.1 Strategy-Budget Interaction Matrix & Concurrency Semantics

When model pools execute candidates across different strategies, budget preflight, reservation, and settlement exhibit different concurrency semantics:

| Strategy | Execution Mechanics | Budget Preflight & Deduction | Consistency Guarantees & Risk Mitigations |
| :--- | :--- | :--- | :--- |
| **`fallback`** | Sequential ($C_0 \to C_1 \to \dots$). Next candidate is invoked only upon retryable failure or quota exhaustion of previous candidate. | Reserve each attempt's estimate against the remaining budget before dispatch. | Reconcile reported usage at actual cost. Started attempts with unknown spend retain their estimate, narrowing the budget available to subsequent attempts. |
| **`parallel`** | Concurrent ensemble (`asyncio.gather`). All candidates run simultaneously for multi-model consensus, voting, or auditing. | Atomically reserve the sum of every candidate's estimate for every allowed attempt before dispatch: $A \sum_i \text{est}(C_i) \le B_{\text{rem}}$, where $A = \text{max\_attempts}$. | Upfront reservation admits the entire ensemble and its retry allowance before any provider I/O. Unused attempt reservations are released. |
| **`first_win`** | Concurrent race (`asyncio.wait(..., return_when=FIRST_COMPLETED)`). First validated response wins; losing tasks are immediately cancelled and drained. | Atomically reserve the same concurrent sum, $A \sum_i \text{est}(C_i)$, before dispatch. Providers may charge losing attempts despite client cancellation. | Drain losing tasks before final reconciliation. Settle reported actual usage, retain the estimate for started attempts with unknown spend, and release unused reservations. |

#### 6.2 Budget Provenance & Dynamic Narrowing (C0 vs C1)

1. **Deployment Ceiling (C0)**: Configured in `RouterConfig` (`CU_ROUTER_VERDICT_MAX_COST_MICROS`, default $100 USD / 100,000,000 micros).
2. **Tenant Manifest Policy (C1)**: Declared in `contextunity.manifest.yaml` under `ModelPoolConfig.budget` and `RouterConductorConfig.budget`, using `BudgetConfig(max_cost_micros, currency="USD")`.
3. **Fail-Closed Narrowing Rule**: Runtime censor and pool executors strictly apply `_narrow_int(c1, c0)`: tenant manifests can only narrow (tighten) operator limits, never widen them.

#### 6.3 Prompt Caching and Unified Model Pricing Catalog

1. **Cached Token Handling**: Provider adapters capture prompt cache usage via versioned provider schemas (`ProviderUsageDetails`, e.g. `anthropic.cache_read_input_tokens`, `openai.cached_input_tokens`, `google.cache_read_input_tokens`). Pricing preflight and settlement distinguish between uncached input tokens, cached read tokens (typically 10%–50% of base input rate), and cache write tokens (e.g. 125% of base rate).
2. **Single Source of Truth (SSOT)**: Hardcoded scattered price tables (`types.py:_PRICE_TABLE`, `cost.py:_COST_TABLE`, `catalog.py`) are unified into a centralized, human- and machine-readable pricing catalog (`model_pricing.yaml`). Operators and automated tools update rates via a standardized schema with verified source citations and timestamps.

### 7. Discrete Classifier Architectural Contract

Discrete decision models (`BaseClassifier`) operate under a dedicated architectural contract distinct from generative LLMs:

- **Selection Semantics**: Classifiers receive structured `ClassificationRequest` (subject, context, candidate options) and return `ClassificationResult` (`selected`, `no_match`, `uncertain`) with confidence scores. Output option IDs are strictly re-validated against the input option set.
- **Capacity Bounds Enforcement**: Classifiers enforce `max_choice_criteria` bounds. When criteria count exceeds capacity, the adapter rejects the request fail-closed before network I/O.
- **Hierarchical 4-Tier Prompt Resolution**:
  1. *Tier 1 (Dynamic Caller Instructions)*: Client-supplied dynamic instructions in `ClassificationRequest.instructions` override defaults.
  2. *Tier 2 (Tool Manifest Declaration)*: Tool declaration instructions in `router.tools.<tool_id>.instructions`.
  3. *Tier 3 (Candidate Model Settings)*: Model-specific instructions in `pool.models[i].settings.prompt`.
  4. *Tier 4 (Fail-Closed)*: Rejection with `ConfigurationError` if no instructions are resolved.

---

## Consequences

### Positive
- **Single-Responsibility Modularity**: Replaces the monolithic god-class with clean, decoupled architectural layers.
- **Multi-Modal Execution Uniformity**: LLMs, Classifiers, and Embeddings share identical fallback, racing, and consensus strategies.
- **Thundering Herd Elimination**: Jittered exponential backoff prevents synchronized retry storms.
- **Zero Token Waste**: Pure prompt forwarding on discrete tool invocations optimizes latency and cost.
- **Economic Governance Parity**: Preflight cost estimation protects both graph workflows and standalone tools against unbudgeted spend.

### Neutral / Negative
- Pipeline coordination: Gateway orchestrates multiple decoupled components (`ModelPoolExecutor`, `RetryExecutor`, `BudgetManager`, `AgenticGuidanceInterceptor`).
- Model implementations must supply pricing metadata to support Level 3 cost estimation.
