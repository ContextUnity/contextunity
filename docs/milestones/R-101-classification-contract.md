---
id: R-101
title: Router classification contract
doc_type: contract
repository: contextunity
project: contextunity
status: active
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
started_at: 2026-10-13T03:22:48+00:00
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
proof_policy: seam-test-first
contract_revision: 3
scope:
- packages/core/src/contextunity/core/manifest/router.py
- packages/core/src/contextunity/core/sdk/models.py
- packages/core/tests/manifest/test_policy_contract.py
- packages/core/tests/manifest/test_models.py
- packages/core/tests/manifest/test_router_classification.py
status: completed
receipt:
  contract_revision: 3
  passed_at: 2026-10-13T10:24:09.108103130+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest packages/core/tests/manifest/test_policy_contract.py packages/core/tests/manifest/test_models.py packages/core/tests/manifest/test_router_classification.py packages/core/tests/test_classification.py services/router/tests/unit/cortex/test_classify.py extensions/commerce/tests/test_matcher_adapter.py -q --tb=line --strict-markers
      exit_code: 0
      tests_passed: 76
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: The refreshed snapshot e156f3f contains exactly the five admitted Core manifest, SDK model, and test paths. The independent auditor confirmed the worktree files match the snapshot, the diff is limited to those paths, and candidate_baseline_head 4a444fc757c539a3967a2a4f3db0e7ed84992819 equals current HEAD. Unrelated worktree changes are not in the candidate.
        claims:
          applicable: true
          evidence: 'The candidate defines strict immutable RouterClassificationSection and ClassificationProfileConfig schemas, plus provider-neutral ClassificationRequest/ClassificationResult models and selected-option validation. Focused tests cover manifest parsing, serialization, immutability, malformed fields/outcomes/thresholds, and option membership; the refreshed build passed 76 tests. Runtime profile projection and capability dispatch remain explicitly deferred under blackboard #33; this task delivers only the schema slice.'
        concurrency:
          applicable: false
          evidence: The candidate changes schemas and deterministic tests only; it does not change concurrent execution, persistence coordination, task claims, or receipt mutation.
        project_isolation:
          applicable: false
          evidence: The candidate does not change workspace/project resolution, filesystem routing, cross-project access, or resource ownership.
        administration:
          applicable: false
          evidence: The candidate changes no migrations, protected configuration, task profiles, hooks, or privileged delivery code.
  decision: pass
  rollup:
    verified_invariants:
    - 'INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider.'
    - 'INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping.'
    - 'INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions) or structured-output fallbacks based on declared model capabilities.'
    - 'INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions.'
    architectural_notes:
    - 'deferred: {"finding":"R-101 still lacks an admitted production task for classification profile projection and runtime resolution.","evidence":["The compiled bundle path in packages/core/src/contextunity/core/manifest/generators.py drops RouterConfigSection.classification, and the existing manifest test expects it to be absent.","The active classify-tool task scope contains only services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py and services/router/tests/unit/cortex/test_classify.py.","platform:classify uses node model/default LLM settings and does not resolve the declared manifest profile."],"authority":{"current_task":"contextunity/R-101:classification-contract","contract_revision":3,"current_scope":"Five Core manifest/SDK schema files","unowned_paths":["packages/core/src/contextunity/core/manifest/generators.py","packages/core/tests/manifest/test_models.py"]},"disposition":"Do not treat the milestone-level INV-CAPABILITY-DISPATCH as complete. Before classifying the R-101 milestone as delivered, amend the future classify-tool contract or admit a sequential profile-projection task that owns the manifest-to-bundle-to-runtime seam and its production-path tests.","review_status":"Independent read-only review completed; Review gate not claimed or submitted."}'
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: not_applicable
        paths: accepted
        project_isolation: not_applicable
```

The typed profile section uses `router.config.classification.profiles` as accepted in
ADR-0019 §§3–4. Update the existing manifest test in `test_models.py` to validate that
public shape while preserving its node-level classification instruction coverage and
fail-closed checks for unsupported fields.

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
status: completed
receipt:
  contract_revision: 1
  passed_at: 2026-10-14T00:51:04.641096872+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/models/test_base_classifier.py services/router/tests/models/test_openai_decisions.py services/router/tests/models/test_jevai.py -q
      exit_code: 0
      tests_passed: 41
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Current status lists exactly nine admitted paths; all nine worktree blobs equal snapshot 65f6494. Eight blobs equal accepted Review rev39 snapshot 189c410; only test_base_classifier.py changes (436e1e049 to 19f8589ce). HEAD equals BUILD rev41 baseline aa82e98. Staged diff and git diff --check are empty; no protected, config, credential, generated, llm/jevai.py, or neighboring path changed.
        claims:
          applicable: true
          evidence: 'Prior independent Review rev39 passed the same six production blobs and two unchanged test blobs. Current fallback.py:38-58 rejects wrappers whose LLM lacks STRUCTURED_OUTPUT; gateway.py:1102-1113 checks both wrapper and underlying capability; test_base_classifier.py:350-400 proves incompatible Jev is skipped. Sole delta at test_base_classifier.py:630-635 explicitly narrows non-None total_cost and uses math.isclose at rel_tol=1e-6/abs_tol=1e-12 for the same three expected costs. Post-edit BUILD rev41 focused tests 41/41 passed; blackboard #122 records Ruff lint/format, BasedPyright 0/0/0, and diff check exit 0; #121 records Router ordinary owner suite 1584 passed, 6 deselected, exit 0. Prior production source evidence remains current by blob equality.'
        concurrency:
          applicable: false
          evidence: Sole delta since accepted Review rev39 is three deterministic test assertions. Production blobs identical; no task-store transaction, revision fencing, receipt rollback, locks, or Git operation code changed.
        project_isolation:
          applicable: false
          evidence: Only nine admitted Router paths in dedicated R-101 worktree changed. No workspace resolver, linked profile, task identity, symlink/traversal, or cross-project path changed.
        administration:
          applicable: false
          evidence: No migration, protected profile, hook, delivery code, receipt, pyproject.toml, or uv.lock edit. BUILD rev41 and REVIEW rev42 use distinct workers. This Review makes no delivery or Git mutation.
  decision: pass
  rollup:
    verified_invariants:
    - 'INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider.'
    - 'INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping.'
    - 'INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions) or structured-output fallbacks based on declared model capabilities.'
    - 'INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions.'
    architectural_notes:
    - 'deferred: Downstream resolver handoff for classify-tool: R-101 now exposes typed `ModelType.CLASSIFIER`, `BaseClassifier` and `ModelCapability.CLASSIFICATION`/`STRUCTURED_OUTPUT`, plus `ModelInvocationGateway.classify(request, candidates, retry_policy=None)` which routes declared native classification models before structured-output LLM fallback candidates. The separately owned classify-tool task (`platform_tools/classify.py`, `test_classify.py`) must resolve the configured Router models and pass that sequence to this gateway method. Registry/classify-tool files were intentionally not changed in this task; integrate against the gateway seam and add caller-level dispatch proof there.'
    - 'decisions: {"kind":"user_decision_scope_and_remediation","finding_ref":17,"decision":"No scope expansion is authorized. Do not edit services/router/src/contextunity/router/modules/models/llm/jevai.py.","authorized_repairs":["Remove ModelCapability.STRUCTURED_OUTPUT from BaseLLM.model_capabilities default, leaving ModelCapability.TEXT_GENERATION.","Keep compatible structured-output providers explicitly capable where current contract and provider implementation support it.","Verify the existing Jev alias response-model repair and native-classifier budget preflight/telemetry repair in the admitted files."],"scope":"Keep the existing nine-path R-101 scope.","regression":"Add or update production-seam tests only within the admitted test files."}'
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: not_applicable
        paths: accepted
        project_isolation: not_applicable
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
