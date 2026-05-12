# Model Provider Contract & Retry Architecture

**Initiative**: `services/router/modules/models/` + `packages/core/manifest/router.py`
**Priority**: High
**Status**: ✅ Complete
**Date**: 2026-05-12
**Depends on**: Token observability centralization (done — `BaseModel.generate()`/`stream()` now auto-emit brain events)

## 1. Context & Goal

The `BaseModel` base class had a minimal contract where 12 LLM providers copy-pasted cross-cutting concerns (cost estimation, ProviderInfo construction, capabilities).

**Goals:**
1. Implement a unified `ModelType` + `BaseLLM` hierarchy to decouple model identity from text-generation logic.
2. Automate infrastructure (cost estimation, `ProviderInfo`) in `BaseLLM` to prevent drift.
3. Remove vestigial `token` parameters from all internal provider methods.
4. Reparent `BaseEmbeddings` into the new `BaseModel` hierarchy.
5. Implement robust manifest-driven retry with three-tier hierarchy.
6. Implement per-node cost budget enforcement.

**Rationale**: 9/12 providers silently reported `total_cost=None`, 22 identical `ProviderInfo` constructions existed, and there was no retry mechanism for transient errors.

## 2. Boundaries & Invariants

**Files affected:**
- `packages/core/src/contextunity/core/manifest/router.py` — `RetryPolicy`, `RetryTrigger`, `ModelsPolicy.budget_usd`
- `packages/core/src/contextunity/core/manifest/models.py` — re-exports
- `services/router/src/contextunity/router/modules/models/base.py` — `BaseModel`, `BaseLLM`, retry loop
- `services/router/src/contextunity/router/modules/models/types.py` — `ModelType`, error types, `ResponseFormat` docstring
- `services/router/src/contextunity/router/modules/models/registry/fallback.py` — `budget_usd` tracking
- All 12 LLM providers — `super().__init__()`, removed boilerplate
- Tests: `test_retry_policy.py` (27 tests), `test_fallback_logic.py` (4 tests)

**Invariants preserved:**
- `ContextToken` protocol unchanged
- `ModelResponse` schema unchanged (backward compatible)
- `FallbackModel` external API unchanged
- All manifest schemas backward compatible (new fields are optional)

## 3. Execution Steps (Embedded ToDo)

### Phase 0: Clean token parameter (vestigial ceremony)
- [x] **0.1** Change `_generate(self, request, *, token=...)` → `_generate(self, request)` in abstract signature
- [x] **0.2** Update `BaseModel.generate()` call: `self._generate(request)` (no token)
- [x] **0.3** Remove `_ = token` from all 25 provider `_generate`/`_stream` implementations
- [x] **0.4** Remove `token` from `FallbackModel._generate`/`_stream` signatures
- [x] **0.5** `ruff check` — zero violations ✅

### Phase 1: Type hierarchy split
- [x] **1.1** Add `ModelType` enum to `types.py`: `LLM`, `EMBEDDINGS`
- [x] **1.2** Rename `BaseModel` → `BaseLLM`; create `BaseModel` as type-agnostic parent
- [x] **1.3** `BaseLLM(BaseModel)` inherits identity, owns `generate()`, `stream()`, `capabilities`
- [x] **1.4** Reparent `BaseEmbeddings` under `BaseModel` with `model_type = EMBEDDINGS`
- [x] **1.5** Class-level `_default_capabilities = ModelCapabilities(supports_text=True)` on `BaseLLM`
- [x] **1.6** Update all 12 provider imports: `from ..base import BaseLLM`
- [x] **1.7** Docstrings updated with new contract

### Phase 2: Auto-cost enrichment
- [x] **2.1** `BaseLLM.generate()` calls `response.usage.estimate_cost(self._model_name)` if `total_cost is None`
- [x] **2.2** `BaseLLM.stream()` calls estimate on `UsageEvent`
- [x] **2.3** Removed explicit `estimate_cost()` from OpenAI, Inception, Vertex (3 providers)
- [x] **2.4** Verified: all 12 providers produce `total_cost` values

### Phase 3: Auto-attach ProviderInfo
- [x] **3.1** `BaseLLM.generate()` auto-attaches `self._provider_info` if `response.raw_provider` is None
- [x] **3.2** Removed 22 inline `ProviderInfo(...)` constructions from providers
- [x] **3.3** Providers that return a different model can still set explicitly

### Phase 4: Provider migration
- [x] **4.1** All 12 LLM providers call `super().__init__(provider=..., model_name=...)`
- [x] **4.2** Removed per-provider `_model_name`, `_model_key`, `_provider_info` assignments
- [x] **4.3** Removed redundant `capabilities` properties where base default suffices
- [x] **4.4** `_BaseLocalOpenAI` dynamic provider handled
- [x] **4.5** `VertexLLM` credential-first init handled
- [x] **4.6** `HuggingFaceLLM` task-based capabilities handled

### Phase 5: RetryPolicy — Manifest schema
- [x] **5.1** `RetryTrigger` Literal type: `rate_limit | timeout | network | response_format`
- [x] **5.2** `RetryPolicy` Pydantic model with fields:
  - `max_attempts` (1–10, default 2)
  - `backoff` (none | fixed | exponential)
  - `base_delay_ms`, `max_delay_ms` (with validation: max ≥ base)
  - `retry_on` (default: `[rate_limit, timeout, network]`)
  - `timeout_sec` (1–300s, default 30)
- [x] **5.3** Three-tier manifest hierarchy:
  - `models.retry` → global default for all model types
  - `models.llm.retry` → per-type override
  - `node.config.retry` → per-node override (structure ready)

### Phase 6: RetryPolicy — Runtime implementation
- [x] **6.1** `BaseModel._RETRYABLE_TRIGGERS = {network, timeout}` — base set
- [x] **6.2** `BaseLLM._RETRYABLE_TRIGGERS = {network, timeout, rate_limit, response_format}` — extended
- [x] **6.3** `BaseLLM._error_to_trigger(err)` — maps exception → trigger key (or None for non-retryable)
- [x] **6.4** `BaseLLM._is_retryable(err, policy)` — checks trigger ∈ `policy.retry_on` ∩ `_RETRYABLE_TRIGGERS`
- [x] **6.5** `BaseLLM._compute_retry_delay(policy, attempt)` — backoff calculation with max_delay cap
- [x] **6.6** `BaseLLM.generate()` retry loop: attempts, timeout_sec budget, backoff sleep, logging
- [x] **6.7** Non-retryable errors (`ModelQuotaExhaustedError`, `ModelCapabilityError`) propagate immediately
- [x] **6.8** `ResponseFormat` docstring updated to reflect retry → fallback flow

### Phase 7: Per-node cost budget
- [x] **7.1** `ModelsPolicy.budget_usd: float | None` — per-node cost cap (at policy level, not per-model)
- [x] **7.2** `ModelBudgetExceededError(ModelError)` — non-retryable, non-fallbackable error type
- [x] **7.3** `FallbackModel.__init__()` accepts `budget_usd` parameter
- [x] **7.4** `FallbackModel._generate_sequential()` tracks cumulative cost across ALL candidates
- [x] **7.5** Budget exceeded → `ModelBudgetExceededError` raised, explicitly re-raised past fallback catch
- [x] **7.6** Design: budget is per-node (not per-model) — prevents "spend all money on primary, then spend more on fallback"

### Phase 8: Testing & verification
- [x] **8.1** `test_retry_policy.py` — 26 tests:
  - Manifest validation (defaults, custom, delay bounds, max_attempts bounds) — 5 tests
  - Backoff calculation (none, fixed, exponential) — 3 tests
  - Retry loop (success, rate_limit, response_format, non-retryable, exhausted, budget, max_attempts=1) — 8 tests
  - Error classification (timeout, rate_limit, response_format, network, quota, unknown) — 7 tests
  - Cost budget via FallbackModel (exceeded, no-limit, within-budget) — 3 tests
- [x] **8.2** `test_fallback_logic.py` — 4 tests: capability filtering, no-compatible, sequential success, retry
- [x] **8.3** Full regression: **807 passed, 0 failed, 9 skipped** ✅
- [x] **8.4** `ruff check` — zero violations ✅

## 4. Design Decisions

### Error taxonomy

| Error | Retryable | Fallbackable | Trigger key |
|-------|-----------|--------------|-------------|
| `ConnectionError` / 5xx | ✅ | ✅ | `network` |
| `ModelTimeoutError` | ✅ | ✅ | `timeout` |
| `ModelRateLimitError` | ✅ | ✅ | `rate_limit` |
| `ModelResponseFormatError` | ✅ (opt-in) | ✅ | `response_format` |
| `ModelQuotaExhaustedError` | ❌ | ✅ | — |
| `ModelCapabilityError` | ❌ | ✅ | — |
| `ModelBudgetExceededError` | ❌ | ❌ (hard stop) | — |

### Retry vs Fallback flow

```
FallbackModel.generate(request, budget_usd=0.50)
  └── for each candidate:
        ├── model.generate(request, retry_policy=...)
        │     └── BaseLLM retry loop
        │           attempt 1 → fail (retryable?) → backoff
        │           attempt 2 → fail (retryable?) → backoff
        │           attempt 3 → raise (retry exhausted)
        ├── success → track cumulative cost → check budget_usd
        ├── ModelBudgetExceededError → HARD STOP (no fallback)
        ├── catch ModelError → next candidate
        └── all exhausted → ModelExhaustedError
```

### Configuration hierarchy

```yaml
models:
  budget_usd: 0.50           # Per-node cost cap (hard stop, all candidates)
  retry:                      # Global retry defaults
    max_attempts: 2
    backoff: exponential
    timeout_sec: 30
    retry_on: [rate_limit, timeout, network]
  llm:
    default: openai/gpt-5-mini
    fallback: [vertex/gemini-2.5-flash]
    retry:                    # Per-type override
      retry_on: [rate_limit, timeout, network, response_format]
      max_attempts: 3
  embeddings:
    default: vertex/text-embedding-005
    # Inherits models.retry without changes
```

### Phase 9: Per-node retry injection
- [x] **9.1** Added `retry` to `_EXECUTOR_KEYS` in LLM node executor (consumed by executor, not forwarded to provider)
- [x] **9.2** Extract `node_config["retry"]` dict → construct `RetryPolicy` with validation + graceful fallback on invalid config
- [x] **9.3** Pass `retry_policy=` to `llm.generate()` when per-node override is set
- [x] **9.4** Added `retry: dict[str, Any]` to `NodeConfig` TypedDict in compiler types

### Phase 10: Production manifest migration
- [x] **10.1** Migrated 7 project YAML files from `ai_model_policy` → `models.llm`:
  - `projects/nszu/contextunity.project.yaml`
  - `projects/traverse/contextunity.project.yaml`
  - `projects/pinkpony/contextunity.project.yaml` (also fixed flat `langfuse_tracing_enabled` → nested `langfuse.tracing_enabled`)
  - `projects/tagrai/contextunity.project.yaml` (also fixed flat `tracing_enabled` → nested `langfuse.tracing_enabled`)
  - `extensions/commerce/contextunity.project.yaml` (with `fallback_secret_refs`)
  - `extensions/rag/contextunity.project.yaml`
  - `packages/core/manifest/examples/contextunity.project.yaml` (golden reference)
- [x] **10.2** Removed legacy `ai_model_policy` docstring reference from `ModelsPolicy`
- [x] **10.3** Zero remaining `ai_model_policy` references in source code

### Phase 11: Graph compiler NodeType tightening
- [x] **11.1** `CompilerNodeSpec.type` tightened from `str` → `Literal["llm", "embeddings", "agent", "tool"]` (mirrors `RouterNodeType` in manifest schema)
- [x] **11.2** Design decision: `NodeType` (execution semantics: how to run the node) stays separate from `ModelType` (model classification: LLM vs embeddings) — correct separation of concerns

### Final verification
- [x] **12.1** Full regression: **791 passed, 0 failed, 9 skipped** ✅
- [x] **12.2** `ruff check` — zero violations ✅
