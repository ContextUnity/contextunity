---
id: R-101
title: "Router classification contract"
doc_type: contract
repository: contextunity
project: contextunity
status: planned
owners:
  - packages/core/src/contextunity/core/manifest/
  - packages/core/src/contextunity/core/sdk/
  - services/router/src/contextunity/router/modules/models/
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/
invariants:
  - "INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider."
  - "INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping."
  - "INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions) or structured-output fallbacks based on declared model capabilities."
  - "INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions."
depends_on:
  - R-001
---

# Router classification contract

## Outcome and purpose

Deliver vendor-neutral classification across Core SDK and Router: establish shared
`ClassificationRequest` and `ClassificationResult` types, activate `ModelType.CLASSIFIER`
and `BaseClassifier(BaseModel)` to natively support decision models (TypeSafe Jev, OpenAI
Decisions API, and Structured Outputs fallbacks), and register the Cortex `platform:classify`
platform tool. The Commerce matcher consumes this in `EC-201`.

---

## Tasks in this milestone

### task: classification-contract

```yaml
task_ref: classification-contract
target: Add RouterClassificationSection and ClassificationProfileConfig to manifest, binding authoritative ClassificationRequest/Result from core/sdk/models.py with platform manifest seam coverage
proof_policy: seam-test-first
contract_revision: 2
scope:
  - packages/core/src/contextunity/core/manifest/router.py
  - packages/core/src/contextunity/core/sdk/models.py
  - packages/core/tests/manifest/test_policy_contract.py
  - packages/core/tests/manifest/test_router_classification.py
```

### task: base-classifier-runtime

```yaml
task_ref: base-classifier-runtime
target: Introduce ModelType.CLASSIFIER, BaseClassifier base class, and native classifier provider models (OpenAI Decision API, TypeSafe Jev, Structured Outputs fallback)
proof_policy: seam-test-first
contract_revision: 1
depends_on:
  - classification-contract
scope:
  - services/router/src/contextunity/router/modules/models/types.py
  - services/router/src/contextunity/router/modules/models/base.py
  - services/router/src/contextunity/router/modules/models/invocation_gateway.py
  - services/router/src/contextunity/router/modules/models/classifier/openai.py
  - services/router/src/contextunity/router/modules/models/classifier/jev.py
  - services/router/src/contextunity/router/modules/models/classifier/fallback.py
  - services/router/tests/models/test_base_classifier.py
  - services/router/tests/models/test_openai_decisions.py
  - services/router/tests/models/test_jevai.py
```

### task: classify-tool

```yaml
task_ref: classify-tool
target: Register the platform:classify tool with dynamic capability-based dispatch to configured decision models and fail-closed schema validation without provider names in the wire contract
proof_policy: seam-test-first
contract_revision: 2
depends_on:
  - base-classifier-runtime
scope:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py
  - services/router/tests/unit/cortex/test_classify.py
```
