---
title: "Router Model Extension Guide"
doc_type: guide
---

# Router Model Extension Guide

This guide establishes the canonical Golden Path for extending ContextRouter's model capabilities. It defines how to implement, configure, and verify both new model providers within existing model types and brand-new model types.

## Architectural Context

ContextRouter enforces a unified, typed model hierarchy rooted at [`BaseModel`](../../services/router/src/contextunity/router/modules/models/base.py) under `services/router/src/contextunity/router/modules/models/`.

Runtime models are divided into three native types declared in [`ModelType`](../../services/router/src/contextunity/router/modules/models/types.py):

| `ModelType` | Base Class | Primary Purpose | SDK Input/Output Seam | Primary Caller Tools |
|---|---|---|---|---|
| `LLM` (`"llm"`) | [`BaseLLM`](../../services/router/src/contextunity/router/modules/models/base.py) | Generative autoregressive text generation and agent reasoning | `ChatPrompt`, `GenerationResult` | `router_generate_content`, `router_review_content` |
| `EMBEDDINGS` (`"embeddings"`) | [`BaseEmbeddings`](../../services/router/src/contextunity/router/modules/models/base.py) | Vector representations for semantic indexing and search | `list[str]`, `list[list[float]]` | `brain_search`, RAG retrieval nodes |
| `CLASSIFIER` (`"classifier"`) | [`BaseClassifier`](../../services/router/src/contextunity/router/modules/models/base.py) | Discrete decision-making, scoring, and entity selection | [`ClassificationRequest`](../../packages/core/src/contextunity/core/sdk/types.py), [`ClassificationResult`](../../packages/core/src/contextunity/core/sdk/types.py) | `platform:classify`, standalone tools |

Each model instance declares its supported [`ModelCapability`](../../services/router/src/contextunity/router/modules/models/types.py) flags (such as `TEXT_GENERATION`, `EMBEDDING`, `CLASSIFICATION`, `STRUCTURED_OUTPUT`, or `TOOL_CALLING`). Callers route by capability, not vendor identity.

---

## Golden Path 1: Adding a Provider to an Existing Model Type

Use this path when integrating a new backend provider for an existing `ModelType` (for example, adding a discrete classifier such as SubQ Snap, or a new LLM provider).

### Step 1: Model Implementation Class

Implement the provider adapter in the corresponding typed directory:
- LLM: `services/router/src/contextunity/router/modules/models/llm/<provider>.py`
- Embeddings: `services/router/src/contextunity/router/modules/models/embeddings/<provider>.py`
- Classifier: `services/router/src/contextunity/router/modules/models/classifier/<provider>.py`

#### Classifier Implementation Contract

A classifier subclass inherits from [`BaseClassifier`](../../services/router/src/contextunity/router/modules/models/base.py):

```python
from __future__ import annotations

from contextunity.core.exceptions import ConfigurationError, PlatformServiceError
from contextunity.core.sdk.types import ClassificationRequest, ClassificationResult
from contextunity.router.modules.models.base import BaseClassifier
from contextunity.router.modules.models.types import ModelCapability, ModelType

class ExampleClassifier(BaseClassifier):
    """Discrete decision classifier adapter for ExampleProvider."""

    model_type = ModelType.CLASSIFIER
    capabilities = {ModelCapability.CLASSIFICATION}

    def __init__(
        self,
        name: str,
        api_key: str | None = None,
        base_url: str = "https://api.example.com/v1",
        timeout_seconds: float = 10.0,
        max_choice_criteria: int | None = None,
    ) -> None:
        super().__init__(name=name)
        self.api_key = api_key
        self.base_url = base_url
        self.timeout_seconds = timeout_seconds
        self.max_choice_criteria = max_choice_criteria

    async def _classify(
        self,
        request: ClassificationRequest,
    ) -> ClassificationResult:
        # 1. Enforce fail-closed credentials and boundary preflights before I/O
        if not self.api_key:
            raise ConfigurationError(f"Model '{self.name}' requires an API key")

        # 2. Enforce capacity limits if declared
        if self.max_choice_criteria and len(request.options) > self.max_choice_criteria:
            raise ConfigurationError(
                f"Option count {len(request.options)} exceeds maximum criteria {self.max_choice_criteria}"
            )

        # 3. Execute bounded network call with timeouts and redacted credentials
        # 4. Map provider payload into typed SDK ClassificationResult
        return ClassificationResult(
            decision="selected",
            selected="opt-1",
            confidence=0.95,
            rationale="Exact SKU match",
        )
```

Invariants:
- Never serialize structured classification into faux conversational text prompts.
- Fail closed with [`ConfigurationError`](../../packages/core/src/contextunity/core/exceptions.py) before initiating network I/O if credentials or option bounds are violated.
- Redact credentials in all trace, span, and logging metadata.

### Step 2: Typed C0 Configuration and Environment Resolution

ContextRouter strictly isolates C0 deployment configuration (operator secrets, endpoints, rate limits) from C1 project manifests ([ADR-0002](../../docs/adr/0002-manifest-first-architecture.md), [ADR-0019](../../docs/adr/0019-router-model-hierarchy-providers-and-capability-dispatch.md)).

1. Define provider settings in [`services/router/src/contextunity/router/core/config/providers.py`](../../services/router/src/contextunity/router/core/config/providers.py):
   ```python
   class ExampleProviderConfig(BaseModel):
       api_key: str | None = Field(default=None, description="Example API key")
       base_url: str = Field(default="https://api.example.com/v1")
       default_model: str = Field(default="example/classifier-v1")
       timeout_seconds: float = Field(default=10.0, ge=1.0, le=60.0)
   ```

2. Wire the provider into `RouterConfig` in [`services/router/src/contextunity/router/core/config/main.py`](../../services/router/src/contextunity/router/core/config/main.py):
   ```python
   example: ExampleProviderConfig = Field(default_factory=ExampleProviderConfig)
   ```
   Add environment variable resolution in `get_core_config()` mapping `CU_ROUTER_EXAMPLE_API_KEY` to `config.example.api_key`.

### Step 3: Registration and Registry Factory Binding

Register native models in [`services/router/src/contextunity/router/modules/models/registry/main.py`](../../services/router/src/contextunity/router/modules/models/registry/main.py):

- For native classifiers, register under `BUILTIN_CLASSIFIERS`:
  ```python
  BUILTIN_CLASSIFIERS: dict[str, type[BaseClassifier]] = {
      "jev/classifier": JevClassifier,
      "openai/decisions": OpenAIDecisionClassifier,
      "example/classifier": ExampleClassifier,
  }
  ```
- Models register under provider-qualified names (`<provider>/<model_name>`).
- Implement or update the factory function resolving instances with credential injection:
  1. Shield token resolution (if running under attenuated node tokens);
  2. C0 provider configuration fallback (`config.example.api_key`).

### Step 4: Manifest Declaration and Model Pools Integration

Consumers reference the model in `contextunity.project.yaml` via direct model references or unified model pools ([ADR-0021](../../docs/adr/0021-manifest-v1alpha10-standalone-tools-and-direct-execution.md), [ADR-0022](../../docs/adr/0022-unified-model-pools-execution-strategies-and-gateway-decomposition.md)):

```yaml
apiVersion: contextunity/v1alpha10
kind: ContextUnityProject
project:
  id: commerce

router:
  config:
    model_pools:
      sku_classifier_pool:
        strategy: fallback
        candidates:
          - model: example/classifier
            secret_ref: tenant-secrets/EXAMPLE_API_KEY
            settings:
              max_choice_criteria: 25
          - model: openai/decisions-v1
            secret_ref: tenant-secrets/OPENAI_API_KEY
  tools:
    matcher_classify:
      tool: platform:classify
      pool: sku_classifier_pool
      instructions: "Match canonical SKU with supplier options."
```

### Step 5: Verification and Seam Testing

Author focused tests verifying the contract seams:
1. **Config parsing**: Validates default settings and rejects out-of-range timeouts or malformed URLs.
2. **Missing credentials**: Proves immediate `ConfigurationError` or `SecurityError` before network dispatch.
3. **Capacity limits**: Proves immediate error when candidate options exceed declared `max_choice_criteria`.
4. **Execution and parsing**: Mocked network transport verifies parsing into `ClassificationResult`.
5. **Pool dispatch**: Verifies execution through [`ModelPoolExecutor`](../../services/router/src/contextunity/router/modules/models/pool_executor.py) under `fallback`, `first_win`, and `parallel` strategies.

---

## Golden Path 2: Adding a Brand-New Model Type

Use this path when introducing an entirely new modality or model category (e.g., `RERANKER`, `MODERATION`, or `AUDIO`) that cannot be mapped to `LLM`, `EMBEDDINGS`, or `CLASSIFIER`.

### Step 1: Extend the ModelType Enumeration

Add the new modality key to [`ModelType`](../../services/router/src/contextunity/router/modules/models/types.py):

```python
class ModelType(str, Enum):
    LLM = "llm"
    EMBEDDINGS = "embeddings"
    CLASSIFIER = "classifier"
    RERANKER = "reranker"  # New model type
```

Declare corresponding capability flags in `ModelCapability` (e.g., `RERANKING = "reranking"`).

### Step 2: Define Typed SDK Data Transfer Objects

Define immutable request and response contracts in `packages/core/src/contextunity/core/sdk/types/`:
- Request DTO: Input data, context, parameters, and bounded options.
- Response DTO: Typed decision/result, confidence score, usage metrics, and provenance.
- Validation helper: Runtime boundary assertion (e.g. `validate_rerank_result`).

### Step 3: Implement Abstract Base Class in Model Hierarchy

Add the base class in [`services/router/src/contextunity/router/modules/models/base.py`](../../services/router/src/contextunity/router/modules/models/base.py) deriving directly from `BaseModel`:

```python
class BaseReranker(BaseModel):
    """Abstract base for semantic reranking models."""

    model_type = ModelType.RERANKER

    @abstractmethod
    async def _rerank(
        self,
        request: RerankRequest,
    ) -> RerankResult:
        """Execute typed reranking request."""
        ...
```

### Step 4: Integrate with ModelPoolExecutor

Update [`ModelPoolExecutor`](../../services/router/src/contextunity/router/modules/models/pool_executor.py) to support candidate execution across all three pool strategies:
- **`fallback`**: Sequential execution across candidates, catching retryable errors (429, 5xx, timeouts) while failing closed on non-retryable errors.
- **`first_win`**: Concurrent race (`asyncio.wait(..., return_when=FIRST_COMPLETED)`), returning the fastest valid response and cancelling outstanding candidate tasks.
- **`parallel`**: Full concurrent invocation (`asyncio.gather`), aggregating per-candidate results into a dictionary for consensus and audit traces.

> [!IMPORTANT]
> Both user-facing project manifests (`packages/core/src/contextunity/core/manifest/router.py`) and internal execution engines (`ModelPoolExecutor`) admit strictly **three** strategies: `fallback`, `first_win`, and `parallel`. Single-model tools are compiled into single-candidate virtual pools executed under `fallback`. There is no separate `direct` mode in manifests or runtime code.

### Step 5: Implement Platform Tool or Caller Seam

If the new model type is invoked through Router's platform tools, implement the corresponding tool in `services/router/src/contextunity/router/cortex/compiler/platform_tools/`:
- Register the tool in `PlatformToolRegistry`.
- Support 4-tier prompt and instructions resolution:
  1. Dynamic caller request override;
  2. Manifest tool declaration instructions;
  3. Candidate model pool settings;
  4. Fail closed when missing.

### Step 6: Manifest Schema Support

Update `packages/core/src/contextunity/core/manifest/router.py`:
- Ensure `ModelPoolCandidate` and `RouterToolConfig` validate the new model references and tool bindings.
- Update manifest generators and tests in `packages/core/tests/manifest/test_models.py`.

---

## Model Pool Execution Strategies and Budget Concurrency Semantics

Model candidates execute under one of three strategies. Budget preflight and deduction differ by concurrency model:

| Strategy | Execution Mechanics | Budget Preflight & Deduction | Consistency Guarantees |
| :--- | :--- | :--- | :--- |
| **`fallback`** | Sequential ($C_0 \to C_1 \to \dots$). Advances to next candidate only after retryable error or quota exhaustion. | Serial preflight: Before candidate $C_i$ runs, estimated cost is compared against the *residual* budget after deducting costs from failed prior attempts $C_{0..i-1}$. | Strict serial consistency. Token reservations and actual spend are deterministic. |
| **`parallel`** | Concurrent ensemble (`asyncio.gather`). Invokes all candidates simultaneously for consensus or voting. | Sum preflight: Total invocation cost is $\sum_{i=1}^N \text{cost}(C_i)$. Preflight **must reserve the sum** of all candidates upfront. | Atomic quorum consistency. Prevents partial ensemble execution where candidate A succeeds but candidate B fails mid-way due to budget exhaustion. |
| **`first_win`** | Concurrent race (`asyncio.wait(FIRST_COMPLETED)`). First validated response wins; other tasks are cancelled (`task.cancel()`). | Ceiling reservation + provider reconciliation: Upstream providers bill for received tokens even if client sockets are aborted. Preflight reserves the worst-case ceiling; after cancellation, actual telemetry settles the balance. | Ceiling reservation with telemetry reconciliation. Protects against budget overrun from concurrent token burn. |

---

## Model Pricing Catalog and Cost Calibration

### Where Do Budgets and Prices Originate?

1. **Deployment Ceiling (C0)**: Operator-level limits in `RouterConfig` (`CU_ROUTER_VERDICT_MAX_COST_MICROS`).
2. **Tenant Policy (C1)**: Tenant manifests (`contextunity.manifest.yaml`) declare pool budgets via `budget_usd` or `max_cost_micros`.
3. **Fail-Closed Narrowing**: C1 can only narrow C0 (`min(c1, c0)`), never widen it.
4. **Cached Tokens**: Bounded counters are tracked via versioned provider schemas (`ProviderUsageDetails`, e.g. `anthropic.cache_read_input_tokens`, `openai.cached_input_tokens`). Pricing preflight and settlement distinguish between uncached input, cached reads (discounted at provider rates), and cache writes.

### Golden Path: Updating Model Pricing

Model rates are maintained in a centralized catalog schema:

1. **Locate or Add Model Entry**: Identify the model key (e.g. `subq/classifier`, `gpt-6-luna`, `claude-sonnet-4.5`).
2. **Specify Pricing Schema**:
   ```yaml
   "<provider>/<model_name>":
     provider: "<provider>"
     input_usd_per_m: <float>       # Rate per 1,000,000 input tokens
     output_usd_per_m: <float>      # Rate per 1,000,000 output tokens
     cache_read_usd_per_m: <float>  # Optional: prompt caching read rate per 1M tokens
     cache_write_usd_per_m: <float> # Optional: prompt caching creation rate per 1M tokens
     source: "<citation_url>"       # Official provider pricing doc
     verified_at: "YYYY-MM-DD"
   ```
3. **Run Validation & Type Check**: Verify that `UsageStats.estimate_cost()` resolves the rates and tests pass (`uv run pytest services/router/tests/unit/`).

---

## Governance and Review Invariants

When adding models or types, automated reviews and quality gates verify:
1. **No direct env reads**: Models never inspect `os.environ`; all parameters flow from `RouterConfig` or explicit candidate `settings`.
2. **Strict C0/C1 boundary**: Project manifests cannot declare arbitrary provider credentials or unvetted URLs.
3. **Fail-closed preflight**: Missing credentials or exceeding configured capacity fails before socket connection.
4. **Clean-slate tests**: All provider tests must pass with strict BasedPyright (`0 errors, 0 warnings`), Ruff formatting, and isolated unit tests.
