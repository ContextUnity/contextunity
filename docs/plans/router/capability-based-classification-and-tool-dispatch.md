---
id: PLAN-003
title: "Capability-based classification and tool dispatch"
doc_type: plan
profile: in_place
status: planned
---

# Capability-based classification and tool dispatch

Area: `router` (queued).

## 1. Outcome and architectural purpose

Router establishes vendor-neutral, capability-matched classification as a native model primitive.
The platform decouples discrete decision-making from conversational LLM generation, enabling
direct execution on fast non-autoregressive decision models (System 1 / Discriminative) while
retaining graceful fallback to autoregressive models with structured outputs (System 2 / Generative).

Core SDK owns the typed manifest rules and neutral request/result schemas. Router owns provider
credentials, budgets, model invocation, validation, and execution tracing. Consumer projects
(such as Commerce in `EC-201`) supply candidate options and domain rules, and retain exclusive
ownership over catalogue writes.

> [!IMPORTANT]
> Invariant: INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider.

> [!IMPORTANT]
> Invariant: INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping.

> [!IMPORTANT]
> Invariant: INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions API) or structured-output fallbacks based on declared model capabilities.

> [!IMPORTANT]
> Invariant: INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions.

---

## 2. Model capability taxonomy: System 1 vs System 2

Rather than hardcoding provider-specific tools (such as `platform:jev_classify`), Router
classifies model capabilities and matches tool requirements to provider classes:

```text
                    ┌──────────────────────────────────────────────┐
                    │            ClassificationRequest             │
                    │ (subject context + schema-bounded options)   │
                    └──────────────────────┬───────────────────────┘
                                           │
                   ┌───────────────────────┴───────────────────────┐
                   ▼                                               ▼
     [System 1 / Decision Class]                     [System 2 / Generative Class]
     - TypeSafe Jev                                  - OpenAI GPT / Claude / Gemini
     - OpenAI Decisions API                          - Mechanism: Structured Outputs
     - Mechanism: 1-pass parallel evaluation         - Mechanism: Tool calling / constrained JSON
```

### System 1: Discrete decision models
- **Characteristics:** Non-autoregressive, scoring all candidate options simultaneously in single-pass evaluation. Extremely low latency and deterministic candidate ranking.
- **Providers:** TypeSafe Jev, OpenAI Decisions API.
- **Semantics:** Takes a bounded list of option IDs with descriptors and scores compatibility against input subject text/attributes. Returns selected option ID with confidence score.

### System 2: Generative models with structured outputs
- **Characteristics:** Autoregressive token generation constrained by grammar or JSON schema (`response_format={"type": "json_schema"}`).
- **Providers:** OpenAI GPT-4o/mini, Anthropic Claude, Google Gemini.
- **Semantics:** Used as fallback when no System 1 provider is configured or available. Constrained to output one of the provided option IDs, `no_match`, or `uncertain`.

---

## 3. Router runtime model hierarchy

Router models derive from `BaseModel` in `services/router/src/contextunity/router/modules/models/base.py`.
Decision models are first-class peers to LLMs and Embeddings, not simulated text generators:

1. **`ModelType.CLASSIFIER`**:
   Activated in `services/router/src/contextunity/router/modules/models/types.py`:
   ```python
   class ModelType(str, Enum):
       LLM = "llm"
       EMBEDDING = "embedding"
       CLASSIFIER = "classifier"
   ```

2. **`BaseClassifier(BaseModel)`**:
   Abstract base class in `services/router/src/contextunity/router/modules/models/base.py`:
   ```python
   class BaseClassifier(BaseModel):
       @abstractmethod
       async def classify(
           self,
           request: ClassificationRequest,
           options: RunOptions | None = None,
       ) -> ClassificationResult:
           ...
   ```
   Eliminates pseudo-text prompt templates, string serialization, and fake token streaming events.

3. **Classifier provider models**:
   - `JevClassifier`: Native HTTP client calling TypeSafe Jev API.
   - `OpenAIDecisionClassifier`: Native client calling OpenAI Decisions API endpoint.
   - `StructuredOutputLLMClassifier`: Wraps an underlying `BaseLLM` with schema-constrained JSON completion as an automatic fallback.

---

## 4. Core SDK and manifest boundary

### Shared neutral schemas (`packages/core/src/contextunity/core/sdk/types.py`)
- `ClassificationOption(id: str, label: str, description: str | None = None, metadata: dict[str, Any] | None = None)`
- `ClassificationRequest(subject: str, context: dict[str, Any], options: list[ClassificationOption], threshold: float | None = None)`
- `ClassificationStatus = Literal["selected", "no_match", "uncertain"]`
- `ClassificationResult(status: ClassificationStatus, selected_id: str | None, confidence: float, reason_code: str | None = None, raw_diagnostics: dict[str, Any] | None = None)`

### Manifest configuration (`contextunity.project.yaml`)
Profiles are versioned under `router.config.classification.profiles.<profile_id>`:
```yaml
router:
  config:
    classification:
      profiles:
        product_matcher_residual:
          purpose: "Select canonical product match from top-10 candidate pool"
          confidence_threshold: 0.85
          fallback_strategy: "structured_llm"
          allowed_outcomes: ["selected", "no_match", "uncertain"]
```
Validation ensures profiles cannot contain endpoint overrides, credentials, or arbitrary code.

---

## 5. Cortex platform tool `platform:classify` and dynamic dispatch

The platform tool is registered in `services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py`:
- Registered name: `platform:classify`.
- Input parameters: `profile_id`, `subject`, `options`, `context`.
- Output: Validated `ClassificationResult` placed on the graph state.

### Dispatch pipeline
1. Resolves `profile_id` against project configuration.
2. Identifies available models matching `ModelCapability.CLASSIFICATION`.
3. If a System 1 classifier (Jev, OpenAI Decisions) is healthy and configured: dispatches directly.
4. If unavailable or unconfigured: invokes the `StructuredOutputLLMClassifier` fallback.
5. Post-execution validation:
   - Verifies `selected_id` belongs strictly to the submitted `options`.
   - Rejects halluncinated IDs; emits `uncertain` with reason `invalid_candidate_id`.
   - Applies `confidence_threshold` from the profile.

---

## 6. Relationship with legacy content tools

Router previously registered six content tools in `platform_tools/content.py`:
`router_classify`, `router_generate_content`, `router_review_content`, `router_filter_content`, `router_plan_content`, and `router_match_semantic`.

- `platform:classify` is a closed-set decision contract ($\le 10$ options), NOT a text generator.
- `router_classify` was a free-form taxonomy JSON prompt on a generic LLM. It remains temporarily for backwards compatibility with legacy `gardener.yaml` until migrated.
- `router_generate_content` and `router_review_content` are generative LLM nodes, superseded by declared manifest model nodes or Commerce Copilot (`EC-401`).
- `router_match_semantic` will be decommissioned once vector search moves to Brain retrieval.

---

## 7. Admitted milestone mapping and consumer pipeline

1. **`R-001` (Router manifest domains and toolkit identity)**:
   Prerequisite. Parses typed Router manifest domains and projects toolkit tool identity.
2. **`R-101` (Router classification contract)**:
   Admitting milestone for this plan:
   - `classification-contract`: SDK request/result types and manifest validation.
   - `base-classifier-runtime`: `ModelType.CLASSIFIER`, `BaseClassifier`, and provider adapters.
   - `classify-tool`: `platform:classify` Cortex tool and capability dispatch.
3. **`EC-201` (Commerce matcher and toolkit registration)**:
   First production consumer:
   - Stage 1: Exact SKU / barcode match.
   - Stage 2: Normalized attribute & taxonomy rule match.
   - Stage 3: Residual candidate set ($\le 10$) passed to `platform:classify`.
   - Stage 4: PIM human review for `no_match` and `uncertain`.
