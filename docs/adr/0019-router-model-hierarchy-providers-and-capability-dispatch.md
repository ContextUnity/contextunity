---
title: "ADR-0019: Router Model Hierarchy, Providers, Configuration, and Tool Capability Dispatch"
doc_type: adr
status: accepted
date: 2026-10-13
---

# ADR-0019: Router Model Hierarchy, Providers, Configuration, and Tool Capability Dispatch

## Context

ContextRouter compiles and executes intelligent workflows across heterogeneous AI providers
(OpenAI, Anthropic, Google Vertex, Inception, HuggingFace, RunPod, and TypeSafe).
Prior implementations exhibited three architectural deficiencies:

1. **Incomplete Model Hierarchy**: While generative models (`BaseLLM`) and vector models (`BaseEmbeddings`)
   were established, discrete decision models (such as OpenAI Decisions API and TypeSafe Jev) had no
   native representation. They were either absent or shoehorned into conversational `BaseLLM` interfaces,
   requiring artificial prompt construction, pseudo-text formatting, and synthetic token streaming.

2. **Scattered Configuration & Credential Authority**: The boundary between deployment-level operator
   credentials/budgets (C0) and project-level model declarations (C1 in `contextunity.project.yaml`)
   lacked an authoritative specification, creating risks of secret leaks or unvalidated provider overrides.

3. **Vendor-Coupled Tools**: Platform tools frequently hardcoded vendor identities (e.g. `router_classify`
   or hypothetical `platform:jev_classify`), preventing dynamic capability-based routing and transparent
   fallbacks (System 1 fast discrete evaluation vs. System 2 structured generation).

---

## Decision

### 1. Unified Model Hierarchy (`BaseModel`)

Router establishes a unified, typed model hierarchy rooted at `BaseModel` in
`services/router/src/contextunity/router/modules/models/base.py`:

```text
                                BaseModel
               ┌────────────────────┼────────────────────┐
               ▼                    ▼                    ▼
            BaseLLM           BaseEmbeddings       BaseClassifier
         (Generative)            (Vectors)          (Discrete)
               │                    │                    │
        OpenAILLM, ...      VertexEmbeddings, ...   OpenAIDecisionClassifier,
                                                    JevClassifier,
                                                    SubQClassifier
```

- **`ModelType` Enumeration** (`modules/models/types.py`):
  - `ModelType.LLM = "llm"`: Generative autoregressive language models.
  - `ModelType.EMBEDDINGS = "embeddings"`: Vector representation and embedding models.
  - `ModelType.CLASSIFIER = "classifier"`: Discrete decision-making and selection models.

- **`BaseClassifier` Contract** (`modules/models/base.py`):
  ```python
  class BaseClassifier(BaseModel):
      """Abstract base for discrete candidate selection and scoring."""

      @abstractmethod
      async def _classify(
          self,
          request: ClassificationRequest,
      ) -> ClassificationResult:
          ...
  ```
  Eliminates pseudo-text prompt wrapping, string serialization, and fake token streaming events.

- **Model Capabilities** (`ModelCapability`):
  Models declare their supported capabilities (e.g., `TEXT_GENERATION`, `EMBEDDING`, `CLASSIFICATION`,
  `STRUCTURED_OUTPUT`, `TOOL_CALLING`). Router tools route requests to models based on declared
  capabilities.

---

### 2. Provider Directory Structure and Model Registry

Provider implementations live strictly in type-specific subdirectories under
`services/router/src/contextunity/router/modules/models/`:

- `modules/models/llm/<provider>.py`: Generative models (`OpenAILLM`, `AnthropicLLM`, `JevAILLM`, `VertexLLM`).
- `modules/models/embeddings/<provider>.py`: Embedding models (`VertexEmbeddings`, `HuggingFaceEmbeddings`).
- `modules/models/classifier/<provider>.py`: Discrete classification models implementing `BaseClassifier`:
  - Native Decision Adapters: Direct clients communicating with remote discrete decision engines, enforcing bounded choice criteria (`max_choice_criteria`) and structured decision semantics.

Structured-output classification executes a native `BaseLLM` resolved by
`ModelRegistry.create_llm` through `ModelInvocationGateway`. A shared typed
request/result codec supplies the structured schema and validates the returned
selection against the submitted options. `ModelPoolExecutor` owns candidate
strategies and retry coordination for native models.

**Model Registry** (`modules/models/registry/`):
- Models register under provider-qualified keys (`<provider>/<model_name>`).
- Resolution routes through capability tags (`ModelCapability.CLASSIFICATION`, `ModelCapability.TEXT_GENERATION`, `ModelCapability.EMBEDDING`).
- The Router resolves provider credentials from caller credentials, Shield capabilities, and C0 provider configuration.

---

### 3. Configuration Authority: C0 Operator vs C1 Manifest

Configuration resolves strictly according to ADR-0002:

- **C0 (Deployment / Operator Scope)**:
  - Configured via `router.yml` and environment variables (provider API keys, base URLs, rate limits).
  - Router owns all provider credentials, network endpoints, budgets, and hardware dispatch.
  - Manifests (C1) CANNOT specify credentials, custom API URLs, or arbitrary code overrides.

- **C1 (Project Manifest Scope)**:
  - Classification profile projection is deferred to a separate task.
  - `platform:classify` accepts bounded, nonblank node/tool instructions. An explicit model key
    must be a structurally valid `provider/model` reference; omitting the key resolves to the C0
    default model. Provider-qualified keys are validated without a provider allowlist.
  - The `ClassificationRequest` contains the subject, context, submitted options, threshold, and an
    optional provider-neutral instructions field.
  - **Dynamic Prompt Resolution**: As codified in ADR-0021 and ADR-0022, `platform:classify` accepts
    client-supplied dynamic instructions in `ClassificationRequest.instructions` as a Tier 1 override.
    When omitted by the caller, instructions fall back to the tool/node manifest declaration (Tier 2),
    candidate model pool settings (Tier 3), or fail closed if no instructions are resolved.
  - C1 cannot supply provider credentials, custom API URLs, or arbitrary code overrides.

---

### 4. Platform Tools and Capability-Based Dynamic Dispatch

Platform tools (in `cortex/compiler/platform_tools/` and `PlatformToolRegistry`) are provider-agnostic:

1. **`platform:classify`**:
   - The platform tool for discrete categorization and entity matching.
   - Receives the canonical SDK `ClassificationRequest` and returns `ClassificationResult` with
     `selected`, `no_match`, or `uncertain` status. A selected option ID must belong to the submitted options.
   - Dynamic Capability Dispatch:
     - Requests route to models declaring `ModelCapability.CLASSIFICATION`.
     - When bound to a native decision classifier, execution is direct and stateless with choice capacity preflight.
     - When bound to a generative model, the instance must declare `ModelCapability.STRUCTURED_OUTPUT`
       and validate its response against the typed SDK schema.
     - Execution participates in the unified model pool, retry, budget, and trace pipeline (ADR-0021, ADR-0022).
   - Post-Execution Validation:
     - Router validates every provider result against the original request and option set.
     - If provider attempts fail, the tool returns `uncertain` without selecting locally.

2. **Generative Content Tools**:
   - Tools requiring complex argumentation or text generation (`router_generate_content`, `router_review_content`) bind to models declaring `ModelCapability.TEXT_GENERATION`.

---

### 5. Implementation Golden Path and Extension Standards

To prevent architectural drift and maintain fail-closed security boundaries, all model and provider extensions adhere to the canonical Golden Path specified in [Router Model Extension Guide](../guides/router-model-extension-guide.md):

1. **Adding a Provider to an Existing `ModelType` (`LLM`, `EMBEDDINGS`, `CLASSIFIER`)**:
   - Subclass `BaseLLM`, `BaseEmbeddings`, or `BaseClassifier` in `modules/models/<type>/<provider>.py`.
   - Implement typed invocation (`_classify`, `_generate`, `_embed`) returning typed SDK DTOs without faux conversational prompt wrapping.
   - Define typed C0 configuration in `core/config/providers.py` and map `CU_ROUTER_*` env vars in `core/config/main.py`.
   - Register provider factory in `modules/models/registry/main.py` (`BUILTIN_CLASSIFIERS` for native decision classifiers).
   - Consume via C1 `model_pools` in `contextunity.project.yaml` with explicit `secret_ref` and per-candidate `settings`.
   - Enforce fail-closed credential and capacity checks before initiating socket I/O.

2. **Introducing a New `ModelType`**:
   - Extend `ModelType` enumeration and declare capability flags in `modules/models/types.py`.
   - Author abstract base class deriving from `BaseModel` in `modules/models/base.py` with typed SDK request/response contracts.
   - Implement multi-strategy execution (`fallback`, `first_win`, `parallel`) in `ModelPoolExecutor`.
   - Wire platform tool dispatcher in `cortex/compiler/platform_tools/` with 4-tier prompt resolution.
   - Update `packages/core` manifest schemas for pool validation.

Canonical step-by-step instructions and code patterns are maintained in [docs/guides/router-model-extension-guide.md](../guides/router-model-extension-guide.md).

---

## Consequences

### Positive
- Unified, consistent architectural pattern for all model types (LLM, Embedding, Classifier).
- Native integration with OpenAI Decisions API and TypeSafe Jev without prompt manipulation.
- Strict C0/C1 boundary prevents security leaks and arbitrary network egress from project manifests.
- Platform tools are vendor-neutral: consumers code against capabilities and contracts, not specific vendors.
- Fail-closed guarantees on candidate selection prevent out-of-vocabulary hallucinations.
- Canonical Golden Path documented in [Router Model Extension Guide](../guides/router-model-extension-guide.md) with explicit test and contract gates.

### Neutral / Negative
- Classification profile projection remains deferred.
- Adding a new model family requires extending `ModelType` and deriving from `BaseModel`.

