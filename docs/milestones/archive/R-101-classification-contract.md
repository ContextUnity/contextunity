---
id: R-101
title: Router classification contract
doc_type: contract
status: completed
closure:
  status: completed
  closed_at: '2026-10-14T06:38:43.717923+00:00'
  closed_commit: bdddf582664335e3a279ff6a9dfe4ca2d6389689
owners:
- packages/core/src/contextunity/core/manifest/
- packages/core/src/contextunity/core/sdk/
- services/router/src/contextunity/router/modules/models/
- services/router/src/contextunity/router/cortex/compiler/platform_tools/
invariants:
- 'INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider.'
- 'INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping.'
- 'INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions) or structured-output fallbacks based on declared model capabilities.'
- 'INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions.'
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
target: Add RouterClassificationSection and ClassificationProfileConfig to the manifest, bind authoritative ClassificationRequest/Result from core/sdk/models.py, and reconcile existing manifest coverage with the accepted classification schema
contract_revision: 3
scope:
- packages/core/src/contextunity/core/manifest/router.py
- packages/core/src/contextunity/core/sdk/models.py
- packages/core/tests/manifest/test_policy_contract.py
- packages/core/tests/manifest/test_models.py
- packages/core/tests/manifest/test_router_classification.py
status: completed
receipt:
  run_id: R-101
  node_cursor: task:classification-contract:deliver
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 3
  candidate_tree: 54da9757cde62a92af8a2a44dd261fad7cfee7c9
  committed_oid: 554d0585a07fa2d090a953f6ba2430a0d4f0b741
  accepted_at: '2026-10-13T10:24:09.108103+00:00'
  rollup:
    verified_invariants:
      applicable:
      - 'INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider.'
      - 'INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping.'
      - 'INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions) or structured-output fallbacks based on declared model capabilities.'
      - 'INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions.'
      verified:
      - 'INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider.'
      - 'INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping.'
      - 'INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions) or structured-output fallbacks based on declared model capabilities.'
      - 'INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions.'
    decisions:
    - 'deferred: {"finding":"R-101 still lacks an admitted production task for classification profile projection and runtime resolution.","evidence":["The compiled bundle path in packages/core/src/contextunity/core/manifest/generators.py drops RouterConfigSection.classification, and the existing manifest test expects it to be absent.","The active classify-tool task scope contains only services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py and services/router/tests/unit/cortex/test_classify.py.","platform:classify uses node model/default LLM settings and does not resolve the declared manifest profile."],"authority":{"current_task":"contextunity/R-101:classification-contract","contract_revision":3,"current_scope":"Five Core manifest/SDK schema files","unowned_paths":["packages/core/src/contextunity/core/manifest/generators.py","packages/core/tests/manifest/test_models.py"]},"disposition":"Do not treat the milestone-level INV-CAPABILITY-DISPATCH as complete. Before
      classifying the R-101 milestone as delivered, amend the future classify-tool contract or admit a sequential profile-projection task that owns the manifest-to-bundle-to-runtime seam and its production-path tests.","review_status":"Independent read-only review completed; Review gate not claimed or submitted."}'
    - 'evidence: {''command_proof'': {''command'': ''uv run --all-packages pytest packages/core/tests/manifest/test_policy_contract.py packages/core/tests/manifest/test_models.py packages/core/tests/manifest/test_router_classification.py packages/core/tests/test_classification.py services/router/tests/unit/cortex/test_classify.py extensions/commerce/tests/test_matcher_adapter.py -q --tb=line --strict-markers'', ''exit_code'': 0, ''tests_passed'': 76, ''tests_failed'': 0}}'
    review_summary: pass (administration=not_applicable, claims=accepted, concurrency=not_applicable, paths=accepted, project_isolation=not_applicable)
```

The typed profile section uses `router.config.classification.profiles` as accepted in
ADR-0019 §§3–4. Update the existing manifest test in `test_models.py` to validate that
public shape while preserving its node-level classification instruction coverage and
fail-closed checks for unsupported fields.

### task: base-classifier-runtime

```yaml
task_ref: base-classifier-runtime
target: Introduce ModelType.CLASSIFIER, BaseClassifier base class, and native classifier provider models (OpenAI Decision API, TypeSafe Jev, Structured Outputs fallback)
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
status: completed
receipt:
  run_id: R-101
  node_cursor: task:base-classifier-runtime:deliver
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 1
  candidate_tree: d21646e64737595addaa63816f4fe35dc50a096f
  committed_oid: 365e3e55793373dc24fb9e004ae98f6bd186f12e
  accepted_at: '2026-10-14T00:51:04.641096+00:00'
  rollup:
    verified_invariants:
      applicable:
      - 'INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider.'
      - 'INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping.'
      - 'INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions) or structured-output fallbacks based on declared model capabilities.'
      - 'INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions.'
      verified:
      - 'INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider.'
      - 'INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping.'
      - 'INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions) or structured-output fallbacks based on declared model capabilities.'
      - 'INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions.'
    decisions:
    - 'deferred: Downstream resolver handoff for classify-tool: R-101 now exposes typed `ModelType.CLASSIFIER`, `BaseClassifier` and `ModelCapability.CLASSIFICATION`/`STRUCTURED_OUTPUT`, plus `ModelInvocationGateway.classify(request, candidates, retry_policy=None)` which routes declared native classification models before structured-output LLM fallback candidates. The separately owned classify-tool task (`platform_tools/classify.py`, `test_classify.py`) must resolve the configured Router models and pass that sequence to this gateway method. Registry/classify-tool files were intentionally not changed in this task; integrate against the gateway seam and add caller-level dispatch proof there.'
    - 'decisions: {"kind":"user_decision_scope_and_remediation","finding_ref":17,"decision":"No scope expansion is authorized. Do not edit services/router/src/contextunity/router/modules/models/llm/jevai.py.","authorized_repairs":["Remove ModelCapability.STRUCTURED_OUTPUT from BaseLLM.model_capabilities default, leaving ModelCapability.TEXT_GENERATION.","Keep compatible structured-output providers explicitly capable where current contract and provider implementation support it.","Verify the existing Jev alias response-model repair and native-classifier budget preflight/telemetry repair in the admitted files."],"scope":"Keep the existing nine-path R-101 scope.","regression":"Add or update production-seam tests only within the admitted test files."}'
    - 'evidence: {''command_proof'': {''command'': ''uv run --all-packages pytest services/router/tests/models/test_base_classifier.py services/router/tests/models/test_openai_decisions.py services/router/tests/models/test_jevai.py -q'', ''exit_code'': 0, ''tests_passed'': 41, ''tests_failed'': 0}}'
    review_summary: pass (administration=not_applicable, claims=accepted, concurrency=not_applicable, paths=accepted, project_isolation=not_applicable)
```

### task: classify-tool

```yaml
task_ref: classify-tool
target: Register the platform:classify tool with dynamic capability-based dispatch to configured decision models and fail-closed schema validation without provider names in the wire contract
contract_revision: 4
depends_on:
- base-classifier-runtime
scope:
- packages/core/src/contextunity/core/sdk/models.py
- packages/core/tests/test_classification.py
- services/router/src/contextunity/router/modules/models/registry/types.py
- services/router/src/contextunity/router/modules/models/registry/main.py
- services/router/src/contextunity/router/modules/models/classifier/fallback.py
- services/router/src/contextunity/router/modules/models/classifier/jev.py
- services/router/src/contextunity/router/modules/models/classifier/openai.py
- services/router/src/contextunity/router/modules/models/invocation_gateway.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py
- services/router/tests/unit/cortex/test_classify.py
- docs/adr/0019-router-model-hierarchy-providers-and-capability-dispatch.md
- services/router/src/contextunity/router/modules/models/llm/openai.py
- services/router/tests/models/test_providers.py
- services/router/tests/models/test_base_classifier.py
status: completed
receipt:
  run_id: R-101
  node_cursor: task:classify-tool:deliver
  gate_id: deliver
  worker_id: independent_reviewer
  claim_revision: 1
  contract_revision: 4
  candidate_tree: 98b7f3d207597f2577cc827e01a949299d994488
  committed_oid: bdddf582664335e3a279ff6a9dfe4ca2d6389689
  accepted_at: '2026-10-14T06:38:43.717923+00:00'
  rollup:
    verified_invariants:
      applicable:
      - 'INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider.'
      - 'INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping.'
      - 'INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions) or structured-output fallbacks based on declared model capabilities.'
      - 'INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions.'
      verified:
      - 'INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider.'
      - 'INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping.'
      - 'INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions) or structured-output fallbacks based on declared model capabilities.'
      - 'INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions.'
    decisions:
    - 'decisions: User Review-Authority decision explicitly approves Contract draft #169 and exactly eleven scope paths: packages/core/src/contextunity/core/sdk/models.py; packages/core/tests/test_classification.py; services/router/src/contextunity/router/modules/models/types.py; registry.py; classifier/fallback.py; classifier/jev.py; classifier/openai.py; invocation_gateway.py (all under that models directory); services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py; services/router/tests/unit/cortex/test_classify.py; docs/adr/0019-classifier-models-and-platform-tool.md. Add optional typed ClassificationRequest.instructions: str|None=None, keep node instructions distinct from context, resolve via classifier_registry and dispatch via ModelInvocationGateway.classify with native JevClassifier/OpenAIDecisionsClassifier priority and capability-compatible StructuredOutputLLMClassifier fallback only when needed. Budget denial/limits must hard-stop fail-closed. C1 profile
      resolution is explicitly deferred to separate profile-projection work; do not edit generators.py or Core manifest validation. services/router/src/contextunity/router/modules/models/llm/jevai.py is explicitly prohibited: TypeSafe Jev is non-autoregressive native decision classification, existing delivered JevClassifier is authoritative; any compatibility/candidate filtering stays in invocation_gateway.py and classifier/fallback.py. Do not reopen completed base-classifier-runtime. Normal source task Contract revision/scoped sync in isolated classify-tool worktree admits the eleven exact paths; no extra docs/type-boundaries path is authorized by this decision. Independent Review and Forge delivery are required.'
    - 'decisions: The approved Contract #169 and user decision #192 are normalized to the existing owner files: modules/models/registry/types.py and modules/models/registry/main.py, and docs/adr/0019-router-model-hierarchy-providers-and-capability-dispatch.md. The differently transcribed names in #192 do not authorize duplicate registry modules or a duplicate ADR. The coordinator approves this path normalization under the user''s same-owner scope authority. Keep C1 profile projection deferred and do not edit modules/models/llm/jevai.py. Any companion internal file required to implement this existing contract must be admitted by a higher contract_revision and scoped task sync before editing.'
    - 'decisions: Under the user''s same-owner companion scope authority, Contract rev3 may additionally admit services/router/src/contextunity/router/modules/models/llm/openai.py and services/router/tests/models/test_providers.py. The existing OpenAILLM Chat Completions implementation sends json_object and validates JSON; the classifier validates ClassificationResult. Advertise compatibility only for the verified gpt-5.6-luna normal-chat instance, retaining TEXT_GENERATION only for unsupported keys and web-search mode. This preserves the configured model identity and existing wire contract. Do not change BaseLLM default capabilities, legacy llm/jevai.py, or claim provider-side json_schema enforcement. Prove supported actual-model JSON transport, unsupported-model rejection, and web-search rejection. SOL preflight #201 supplies current-source evidence. Sync and new Contract admission must precede source edits.'
    - 'decisions: Contract revision 3 scope normalization decision (English): The accepted classify-tool work will use the existing owner modules, not duplicate or overwrite delivered base-classifier files. The earlier shorthand/proposed Router paths `services/router/src/contextunity/router/modules/models/types.py` and `.../models/registry.py` normalize to the live registry files `services/router/src/contextunity/router/modules/models/registry/types.py` and `.../models/registry/main.py`; the delivered `modules/models/types.py` remains owned by completed base-classifier-runtime. The approved ADR path normalizes to the existing canonical `docs/adr/0019-router-model-hierarchy-providers-and-capability-dispatch.md`; do not create `0019-classifier-models-and-platform-tool.md`. Coordinator-approved same-Router companion adds `services/router/src/contextunity/router/modules/models/llm/openai.py` and `services/router/tests/models/test_providers.py`: only registry-created `openai/gpt-5.6-luna` normal-chat
      instances may declare structured-output compatibility; arbitrary models and web-search instances remain text-only. This means existing JSON-object request handling plus typed result validation; it does not claim JSON Schema provider enforcement. Keep model identity, no gpt-5.6-luna -> native gpt-6-luna remap, no BaseLLM global capability change, no `llm/jevai.py`, and no C1 profile projection (deferred). Receipts will receive only the source-authorized canonical `receipt.commit` fields before one scoped sync.'
    - 'decisions: Coordinator approves adding services/router/tests/models/test_base_classifier.py as a same-owner companion test path in contract revision 4, under the user''s standing internal-scope authority. Two existing owner tests still expect ModelExhaustedError after budget denial; exact source proves the admitted hard-stop now rethrows ModelBudgetExceededError before another provider call. Amend both oracles to assert direct budget denial, zero fallback calls, exactly one failed attempt, and unchanged post-denial token/cost counters. Preserve the separately sufficiently-budgeted provider/schema exhaustion oracle. This aligns tests with the already approved budget hard-stop invariant and does not alter legacy llm/jevai.py, C1 deferral, provider identity, or public model capability defaults. Update the own milestone task revision and exact scope, perform scoped sync, reacquire gates, and retain/replay valid behavioral Red evidence under the proof policy. Do not relabel obsolete expectation
      failures as the new behavioral Red.'
    - 'evidence: {''command_proof'': {''command'': ''uv run --all-packages pytest packages/core/tests/test_classification.py services/router/tests/unit/cortex/test_classify.py services/router/tests/models/test_base_classifier.py services/router/tests/models/test_invocation_gateway.py services/router/tests/models/test_invocation_fallback_gateway.py services/router/tests/models/test_providers.py -q --tb=short'', ''exit_code'': 0, ''tests_passed'': 105, ''tests_failed'': 0, ''log'': ''UV_FROZEN=1, terminal 105 passed, 1 third-party LangChain deprecation warning. Final ordinary pre-push gate UV_FROZEN=1 python3 scripts/test_gate.py pre-push: terminal exit 0, job shell_dd1f8675b204492d, archive 95b37462ae171d55. Counts core 1095, CLI 146, Brain 1115, Forge 155, Router 1609, Shield 320, Worker 150, Commerce 31, RAG 88, Spatial 1, root 262: 4972 passed total. Marker deselections 22 (Brain 4, Router 6, Shield 4, RAG 8); no skips. BasedPyright 0 errors/warnings/notes; architecture_router 19 passed;
      runtime-boundary guards passed; Ruff check + format passed (13 Python files); git diff --check passed. Stable complete binary diff SHA256 b46439ffc2ad5e3cb2feeb6d3168291f285b1b3c5b5e0673aa70e8fd927574d3. Candidate baseline HEAD 2c203232d55e1c849cc38caba288912294de941f. No source edits after the final ordinary gate.''}}'
    review_summary: pass (administration=not_applicable, claims=accepted, concurrency=not_applicable, paths=accepted, project_isolation=not_applicable)
```

Contract revision 3 adds the provider-neutral optional `ClassificationRequest.instructions` field and routes the C3 node instruction into that field without changing `context`. The Router registry resolves native Jev and OpenAI Decisions candidates by their configured keys and sends them through `ModelInvocationGateway.classify`; C0 credentials, budget enforcement, and fail-closed validation remain Router-owned. A structured-output fallback is eligible only when its concrete model instance declares the capability. The approved OpenAI companion is limited to the registry-created `openai/gpt-5.6-luna` normal-chat instance; its existing JSON-object response mode plus Router typed-result validation is the supported fallback contract. Arbitrary OpenAI models and web-search instances remain text-only, and model identity is preserved.

Contract revision 4 adds owner-level budget regression coverage in
`services/router/tests/models/test_base_classifier.py`. An active GraphRun budget
denial propagates as `ModelBudgetExceededError` before native or structured
fallback provider work, records one failed model attempt, and leaves token and
cost totals unchanged. A separate sufficiently budgeted provider or response
failure remains candidate exhaustion with its underlying `ModelError` cause.

C1 classification-profile projection remains deferred to separate profile-projection work. This task does not alter manifest generators or validation, change `BaseLLM` defaults, edit `modules/models/llm/jevai.py`, or map the Commerce model key to another provider/model.
