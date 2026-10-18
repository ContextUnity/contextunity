---
title: "ADR-0023: Authoritative Model Pricing Catalog, Multimodal Capability Tiers, and Manifest Pool Typing"
doc_type: adr
status: accepted
date: 2026-10-19
---

# ADR-0023: Authoritative Model Pricing Catalog, Multimodal Capability Tiers, and Manifest Pool Typing

## Context

Prior iterations of ContextRouter managed model pricing, model definitions, and dispatch through fragmented and loosely coupled mechanisms:

1. **Fragmented Price Tables and Silent Drift**: Token pricing rates were duplicated between Router's internal `UsageStats._PRICE_TABLE` in `types.py` and Forge's dashboard `_COST_TABLE` in `cost.py`. Neither supported prompt caching read discounts, leading to inaccurate budget preflights, divergent financial calculations, and container isolation issues when Forge attempted to import Router modules.
2. **Brittle Hardcoded Model Identifiers**: Manifests, node definitions, and unit tests hardcoded concrete release strings (e.g. `gpt-5.6-luna`), tightly coupling business logic to ephemeral provider model names and causing widespread test breakage upon upstream version deprecations.
3. **Runaway Financial Risk on Frontier Models**: High-cost autonomous models (such as `gpt-6-astra` at $20/$100 per 1M tokens and `claude-fable-5-1` at $10/$50 per 1M tokens) were previously lumped into a generic "reasoning" classification alongside cost-optimized production models (`gpt-6.1-sol` at $4/$20 per 1M tokens). Automated fallback or pool dispatch risked routing requests to 5x more expensive models, exhausting project budgets.
4. **Untyped Model Pools in Manifests**: The `ModelPoolConfig` schema in `packages/core/src/contextunity/core/manifest/router.py` defined execution strategies (`fallback`, `first_win`, `parallel`) and candidate lists, but lacked a declared modality type. This created the hazard of mixing incompatible model contracts (e.g. discrete classifiers returning categorical decisions with zero output tokens vs. streaming generative LLMs) within the same candidate pool.
5. **Execution Priority vs. Capability Confusion**: Upstream provider features like OpenAI Service Tiers (`service_tier: "fast"`) and Anthropic Fast Mode were conflated with model intelligence classes, lacking a formal pricing multiplier framework.
6. **Absence of Vector Embeddings and Local Model Semantics**: Embedding models lacked explicit token pricing accounting, and local execution backends (`local/*` via Ollama and `local-vllm/*` via vLLM) lacked a formalized zero-cost financial bypass contract.

---

## Decision

ContextRouter adopts an authoritative, catalog-driven architecture governing model pricing, capability tiers, manifest pool typing, and credential resolution.

### 1. Unified Authoritative Model Catalog (SSOT)

All supported models, provider mappings, capability tiers, and pricing bands are centralized into a single authoritative YAML file (`services/router/src/contextunity/router/modules/models/data/model_pricing.yaml`) validated by a typed Pydantic engine (`pricing.py`):

1. **Single Source of Truth**: All ad-hoc price tables (`_PRICE_TABLE`, `_COST_TABLE`) are permanently deprecated and purged. All token cost calculations (`UsageStats.estimate_cost`, budget preflight, and telemetry settlement) delegate exclusively to `ModelPriceCatalog`.
2. **Pydantic Model Schema (`ModelPriceEntry`)**:
   - `model_key`: Canonical qualified identifier (e.g. `openai/gpt-6-luna`, `subq/classifier`, `openai/text-embedding-3-small`).
   - `model_type`: Modality contract: `llm`, `classifier`, or `embedding`.
   - `tier`: Standardized capability tier.
   - `provider`: Provider adapter binding (`openai`, `anthropic`, `vertex`, `subq`, `typesafe`, `voyage`, `huggingface`, `local`).
   - `supports_fast_mode`: Boolean flag indicating whether upstream API supports priority low-latency processing.
   - `rates`: Versioned, effective-date token rates per 1,000,000 tokens (`input_per_million`, `output_per_million`, `cached_input_per_million`).

---

### 2. Modality Typing and Pool Homogeneity (`ModelPoolConfig.type`)

Model pools in project manifests (`packages/core/src/contextunity/core/manifest/router.py`) must be strictly homogenous with respect to model modality:

```python
ModelPoolType = Literal["llm", "classifier", "embedding"]

class ModelPoolConfig(RouterManifestModel):
    """Named model pool configuration with explicit modality type and execution strategy."""

    type: ModelPoolType = Field(
        default="llm",
        description="Model modality/contract for all pool candidates: llm, classifier, or embedding",
    )
    strategy: ModelPoolStrategy = Field(
        default="fallback",
        description="Execution strategy across pool candidates (fallback, first_win, parallel)",
    )
    models: list[ModelPoolCandidate] = Field(
        ...,
        min_length=1,
        description="Ordered list of candidate models matching the declared pool type",
    )
```

**Compiler Enforcement**: The Router manifest compiler validates every candidate in `models` against the Catalog. A pool declared with `type: classifier` rejects candidates of type `llm` or `embedding` at compilation time before any runtime initialization.

---

### 3. Four-Tier Generative LLM Hierarchy & Frontier Isolation

To prevent runaway budget exhaustion and decouple callers from volatile model versions, generative LLMs (`model_type: llm`) are categorized into four distinct capability tiers:

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        Generative LLM Tiers                            │
├───────────────┬───────────────────────────────────┬────────────────────┤
│ Tier          │ Models & Rates (USD / 1M tokens)   │ Primary Role       │
├───────────────┼───────────────────────────────────┼────────────────────┤
│ frontier      │ openai/gpt-6-astra   ($20 In/$100 Out) │ Autonomous agents, │
│               │ anthropic/claude-fable-5-1 ($10 In/$50 Out) │ deep architecture  │
├───────────────┼───────────────────────────────────┼────────────────────┤
│ reasoning     │ openai/gpt-6.1-sol    ($4 In/$20 Out) │ Complex planning,  │
│               │ anthropic/claude-opus-5-5 ($4 In/$20 Out) │ deep code analysis │
│               │ vertex/gemini-4-argon ($4 In/$20 Out) │ & formal logic     │
├───────────────┼───────────────────────────────────┼────────────────────┤
│ balanced      │ openai/gpt-6-luna (Def) ($0.20 In/$1 Out) │ Full agentic cycle,│
│               │ anthropic/claude-sonnet-5-5 ($2 In/$10 Out)│ general coding,    │
│               │ vertex/gemini-3.7-flash ($0.75 In/$3.75 Out)│ tool execution     │
├───────────────┼───────────────────────────────────┼────────────────────┤
│ fast          │ anthropic/claude-haiku-5-5 ($0.10 In/$0.50) │ Sub-second tasks,  │
│               │ vertex/gemini-2.5-flash-lite ($0.10 In/$0.40)│ micro-summaries,   │
│               │                                   │ guardrails         │
└───────────────┴───────────────────────────────────┴────────────────────┘
```

**Frontier Tier Isolation**: The `frontier` tier is explicitly isolated. Automatic fallback chains, virtual pools, and standard reasoning dispatchers **cannot** escalate to `frontier` models unless the manifest or caller explicitly requests `tier: frontier`.

---

### 4. Decoupled Execution Service Tiers (Fast Mode Multipliers)

Provider execution priorities are orthogonal to model capability tiers and are governed by a multiplier framework:

- **`standard`** (1.0x multiplier): Default pay-as-you-go processing.
- **`fast` / `priority`** (2.0x multiplier): Low-latency prioritized throughput via OpenAI `service_tier: "fast"` or Anthropic Fast Mode (e.g. Claude Opus 5.5). Billed at exactly double standard token rates.
- **`flex` / `batch`** (0.5x multiplier): Asynchronous batch processing with a 50% discount on input and output tokens.

---

### 5. Native Vector Embeddings Support

Vector embedding models (`model_type: embedding`) are first-class catalog citizens with zero output token billing:

1. **`tier: small` (High-Volume / Standard RAG)**:
   - `openai/text-embedding-3-small`: $0.02 / 1M tokens.
   - `voyage/voyage-4-lite`: $0.02 / 1M tokens (Anthropic official partner).
   - `vertex/text-embedding-005`: $0.10 / 1M tokens.
   - `hf/sentence-transformers`: $0.00 / 1M tokens (local hosted).
2. **`tier: large` (Multimodal / High-Dimensional RAG)**:
   - `openai/text-embedding-3-large`: $0.13 / 1M tokens (3072 dimensions, Matryoshka support).
   - `voyage/voyage-4`: $0.06 / 1M tokens (Anthropic official partner).
   - `vertex/gemini-embedding-001`: $0.15 / 1M tokens (multimodal vector space).

---

### 6. Zero-Cost Policy for Local and Free Models

Local inference servers and zero-cost cloud tiers are first-class members:

1. **Local Model Wildcards**: Models prefixed with `local/*` (Ollama) or `local-vllm/*` (vLLM) are resolved with $0.00 input, output, and cache rates:
   ```yaml
   input_per_million: "0.00"
   output_per_million: "0.00"
   cached_input_per_million: "0.00"
   ```
2. **Financial Bypass**: Local models bypass Level 3 monetary budget preflight restrictions while continuing to enforce Level 1 invocation token limits and model context boundaries.
3. **Tier Defaults**: Local models can be designated as the default candidate for any tier within project manifests (e.g. `tier_defaults.balanced: "local-vllm/qwen-2.5-coder-32b"`).

---

### 7. Runtime Credential Resolution Fallback (BYOK vs. Managed)

Candidate credential resolution in model pools follows a strict fallback contract:

1. **Declared `secret_ref` (BYOK)**: If a pool candidate specifies `secret_ref: "KEY_NAME"`, Router resolves the secret through the project tenant key vault (Shield).
2. **Omitted `secret_ref` (Managed Platform Fallback)**: If `secret_ref` is omitted or `None`, Router automatically injects its own runtime environment credentials (`RouterConfig.openai.api_key`, `RouterConfig.subq.api_key`, `RouterConfig.anthropic.api_key`). Project manifests do not need to manage provider API keys unless custom billing is required.

---

### 8. Budget Hierarchy & Strategy-Budget Matrix

The Catalog integrates directly with the 3-level budget hierarchy (Level 1 Invocation $\rightarrow$ Level 2 Pool Ceiling $\rightarrow$ Level 3 Model Rates):

```text
┌─────────────┬───────────────────────────┬───────────────────────────────────────────────────────┐
│ Strategy    │ Execution Behavior        │ Level 3 Preflight & Settlement Contract               │
├─────────────┼───────────────────────────┼───────────────────────────────────────────────────────┤
│ fallback    │ Sequential (C0 -> C1 ...) │ Preflights C0 cold rate. If C0 fails, checks residual │
│             │                           │ budget against C1 rate. Settles actual tokens.        │
├─────────────┼───────────────────────────┼───────────────────────────────────────────────────────┤
│ parallel    │ Concurrent (asyncio.gather│ Preflights sum of cold rates: ∑ Cost(Ci). Fails       │
│             │                           │ closed if total exceeds budget. Settles all outputs.  │
├─────────────┼───────────────────────────┼───────────────────────────────────────────────────────┤
│ first_win   │ Race (asyncio.wait FIRST) │ Preflights worst-case candidate ceiling: max(Cost(Ci))│
│             │                           │ to prevent quota breach. Settles actual consumed.     │
└─────────────┴───────────────────────────┴───────────────────────────────────────────────────────┘
```

---

## Consequences

### Positive
- **Guaranteed Consistency**: All token accounting across Router, Conductor, and Forge draws from a single canonical price book.
- **Fail-Closed Type Safety**: Manifest model pools cannot mix incompatible modalities (e.g. classifiers vs. LLMs).
- **Protection from Catastrophic Budget Burns**: Frontier models (Astra, Fable) cannot be invoked by unconstrained automated fallback chains.
- **Transparent Local & Partner Ecosystem**: Local execution (Ollama/vLLM) and Anthropic-endorsed embeddings (Voyage AI) are officially formalized.

### Neutral
- Project manifests can leverage `type: llm` as default, preserving backwards compatibility for existing pool definitions while enabling strict modality validation.
