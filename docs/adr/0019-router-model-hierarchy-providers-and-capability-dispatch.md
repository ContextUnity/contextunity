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
                                                    StructuredOutputLLMClassifier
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
- `modules/models/classifier/<provider>.py`: Discrete classification models:
  - `OpenAIDecisionClassifier(BaseClassifier)`: Direct client to OpenAI Decisions API.
  - `JevClassifier(BaseClassifier)`: Direct client to TypeSafe System One API.
  - `StructuredOutputLLMClassifier(BaseClassifier)`: JSON-object fallback wrapping a `BaseLLM`
    that declares structured-output capability; Router validates its result against the typed SDK schema.

**Model Registry** (`modules/models/registry/`):
- Text and embedding models register under provider-qualified keys such as `openai/gpt-5.6-luna`.
- Native classifiers use the explicit keys `openai/decisions` and `jev/classifier`.
- The Router resolves provider credentials from caller credentials, Shield capabilities, and C0 provider configuration.

---

### 3. Configuration Authority: C0 Operator vs C1 Manifest

Configuration resolves strictly according to ADR-0002:

- **C0 (Deployment / Operator Scope)**:
  - Configured via `router.yml` and environment variables (`OPENAI_API_KEY`, `JEV_API_KEY`, base URLs, rate limits).
  - Router owns all provider credentials, network endpoints, budgets, and hardware dispatch.
  - Manifests (C1) CANNOT specify credentials, custom API URLs, or arbitrary code overrides.

- **C1 (Project Manifest Scope)**:
  - Classification profile projection is deferred to a separate task.
  - `platform:classify` accepts bounded, nonblank node-owned instructions. An explicit model key
    must be a structurally valid `provider/model` reference; omitting the key resolves to the C0
    default model. Provider-qualified keys are validated without a provider allowlist.
  - The `ClassificationRequest` contains the subject, context, submitted options, threshold, and an
    optional provider-neutral instructions field. The platform tool rejects input instructions and
    binds its node instructions separately from request context.
  - C1 cannot supply provider credentials, custom API URLs, or arbitrary code overrides.

---

### 4. Platform Tools and Capability-Based Dynamic Dispatch

Platform tools (in `cortex/compiler/platform_tools/` and `PlatformToolRegistry`) are provider-agnostic:

1. **`platform:classify`**:
   - The platform tool for discrete categorization and entity matching (e.g., product matcher in `EC-201`).
   - Receives the canonical SDK `ClassificationRequest` and returns `ClassificationResult` with
     `selected`, `no_match`, or `uncertain` status. A selected option ID must belong to the submitted options.
   - Dynamic Dispatch:
     - Native keys `jev/classifier` and `openai/decisions` resolve to provider-native `BaseClassifier` adapters.
     - Other configured keys resolve to an LLM and are eligible only when the instance declares
       `ModelCapability.STRUCTURED_OUTPUT`.
     - The normal-chat `openai/gpt-5.6-luna` instance declares JSON-object structured-output support;
       its web-search path and unsupported OpenAI model names remain text-generation only.
     - Structured-output invocation uses `ModelInvocationGateway` with caller context, budget,
       retry, and telemetry policy. Budget denials propagate without trying another candidate.
   - Post-Execution Validation:
     - Router validates every provider result against the original request and option set.
     - If provider attempts fail, the tool returns `uncertain` without selecting locally.

2. **Generative Content Tools**:
   - Tools requiring complex argumentation or text generation (`router_generate_content`, `router_review_content`) bind to models declaring `ModelCapability.TEXT_GENERATION`.

---

## Consequences

### Positive
- Unified, consistent architectural pattern for all model types (LLM, Embedding, Classifier).
- Native integration with OpenAI Decisions API and TypeSafe Jev without prompt manipulation.
- Strict C0/C1 boundary prevents security leaks and arbitrary network egress from project manifests.
- Platform tools are vendor-neutral: consumers code against capabilities and contracts, not specific vendors.
- Fail-closed guarantees on candidate selection prevent out-of-vocabulary hallucinations.

### Neutral / Negative
- Classification profile projection remains deferred.
- Adding a new model family requires extending `ModelType` and deriving from `BaseModel`.
