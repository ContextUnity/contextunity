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
  - `ModelType.EMBEDDING = "embedding"`: Vector representation and embedding models.
  - `ModelType.CLASSIFIER = "classifier"`: Discrete decision-making and selection models.

- **`BaseClassifier` Contract** (`modules/models/base.py`):
  ```python
  class BaseClassifier(BaseModel):
      """Abstract base for discrete candidate selection and scoring."""

      @abstractmethod
      async def classify(
          self,
          request: ClassificationRequest,
          options: RunOptions | None = None,
      ) -> ClassificationResult:
          ...
  ```
  Eliminates pseudo-text prompt wrapping, string serialization, and fake token streaming events.

- **Model Capabilities** (`ModelCapability`):
  Models declare their supported capabilities (e.g., `TEXT_GENERATION`, `EMBEDDING`, `CLASSIFICATION`,
  `STRUCTURED_OUTPUT`, `TOOL_CALLING`). Router tools route requests to models based on required
  capabilities rather than vendor names.

---

### 2. Provider Directory Structure and Model Registry

Provider implementations live strictly in type-specific subdirectories under
`services/router/src/contextunity/router/modules/models/`:

- `modules/models/llm/<provider>.py`: Generative models (`OpenAILLM`, `AnthropicLLM`, `JevAILLM`, `VertexLLM`).
- `modules/models/embeddings/<provider>.py`: Embedding models (`VertexEmbeddings`, `HuggingFaceEmbeddings`).
- `modules/models/classifier/<provider>.py`: Discrete classification models:
  - `OpenAIDecisionClassifier(BaseClassifier)`: Direct client to OpenAI Decisions API.
  - `JevClassifier(BaseClassifier)`: Direct client to TypeSafe Jev System 1 API.
  - `StructuredOutputLLMClassifier(BaseClassifier)`: System 2 fallback wrapping an underlying `BaseLLM` with constrained JSON schema.

**Model Registry** (`modules/models/registry/`):
- Models register under provider-qualified keys: `<provider>/<model_name>` (e.g. `openai/decisions`, `jev/classifier`, `openai/gpt-4o`).
- Singleton registry manages resolution, health checks, and fallback chains according to `ModelSelectionStrategy`.

---

### 3. Configuration Authority: C0 Operator vs C1 Manifest

Configuration resolves strictly according to ADR-0002:

- **C0 (Deployment / Operator Scope)**:
  - Configured via `router.yml` and environment variables (`OPENAI_API_KEY`, `JEV_API_KEY`, base URLs, rate limits).
  - Router owns all provider credentials, network endpoints, budgets, and hardware dispatch.
  - Manifests (C1) CANNOT specify credentials, custom API URLs, or arbitrary code overrides.

- **C1 (Project Manifest Scope)**:
  - Defined in `contextunity.project.yaml` under typed sections:
    ```yaml
    router:
      config:
        models:
          primary: "openai/gpt-4o"
          embeddings: "vertex/text-embedding-004"
        classification:
          profiles:
            product_matcher:
              purpose: "Select canonical product match from candidate pool"
              confidence_threshold: 0.85
              fallback_strategy: "structured_llm"
              allowed_outcomes: ["selected", "no_match", "uncertain"]
    ```
  - C1 declares intent, thresholds, and profile parameters. It cannot override C0 security controls (`hard-deny`).

---

### 4. Platform Tools and Capability-Based Dynamic Dispatch

Platform tools (in `cortex/compiler/platform_tools/` and `PlatformToolRegistry`) are provider-agnostic:

1. **`platform:classify`**:
   - The platform tool for discrete categorization and entity matching (e.g., product matcher in `EC-201`).
   - Receives neutral SDK contracts: `ClassificationRequest(subject, context, options, threshold)`.
   - Candidate pool boundary: bounded to $\le 10$ candidates per request.
   - Dynamic Dispatch:
     - Resolves the profile from manifest `router.config.classification.profiles.<profile_id>`.
     - Selects a configured model declaring `ModelCapability.CLASSIFICATION`.
     - If a native System 1 classifier (`openai/decisions`, `jev/classifier`) is healthy: invokes it directly in 1-pass parallel evaluation.
     - Fallback: invokes `StructuredOutputLLMClassifier` (System 2 fallback).
   - Post-Execution Validation:
     - Verifies `selected_id` strictly belongs to the supplied options. Hallucinated IDs are rejected and mapped to `uncertain` with reason `invalid_candidate_id`.
     - Returns validated `ClassificationResult` with status: `selected`, `no_match`, or `uncertain`.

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
- Projects using classification must declare typed `router.config.classification` profiles in `contextunity.project.yaml`.
- Adding a new model family requires extending `ModelType` and deriving from `BaseModel`.
