---
id: R-101
title: Router classification contract
doc_type: contract
repository: contextunity
project: contextunity
status: completed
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
  commit: 554d0585a07fa2d090a953f6ba2430a0d4f0b741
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
  commit: 365e3e55793373dc24fb9e004ae98f6bd186f12e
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
  commit: bdddf582664335e3a279ff6a9dfe4ca2d6389689
  contract_revision: 4
  passed_at: 2026-10-14T06:38:43.717923712+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest packages/core/tests/test_classification.py services/router/tests/unit/cortex/test_classify.py services/router/tests/models/test_base_classifier.py services/router/tests/models/test_invocation_gateway.py services/router/tests/models/test_invocation_fallback_gateway.py services/router/tests/models/test_providers.py -q --tb=short
      exit_code: 0
      tests_passed: 105
      tests_failed: 0
      log: 'UV_FROZEN=1, terminal 105 passed, 1 third-party LangChain deprecation warning. Final ordinary pre-push gate UV_FROZEN=1 python3 scripts/test_gate.py pre-push: terminal exit 0, job shell_dd1f8675b204492d, archive 95b37462ae171d55. Counts core 1095, CLI 146, Brain 1115, Forge 155, Router 1609, Shield 320, Worker 150, Commerce 31, RAG 88, Spatial 1, root 262: 4972 passed total. Marker deselections 22 (Brain 4, Router 6, Shield 4, RAG 8); no skips. BasedPyright 0 errors/warnings/notes; architecture_router 19 passed; runtime-boundary guards passed; Ruff check + format passed (13 Python files); git diff --check passed. Stable complete binary diff SHA256 b46439ffc2ad5e3cb2feeb6d3168291f285b1b3c5b5e0673aa70e8fd927574d3. Candidate baseline HEAD 2c203232d55e1c849cc38caba288912294de941f. No source edits after the final ordinary gate.'
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: 'Complete binary diff SHA256 b46439ffc2ad5e3cb2feeb6d3168291f285b1b3c5b5e0673aa70e8fd927574d3, unchanged after independent tests. HEAD equals baseline 2c203232d55e1c849cc38caba288912294de941f. All 14 admitted source/test/ADR blobs match accepted Build18 snapshot 8f79a5485f8f6094c5100c91197ead8262dbec7d; only own milestone metadata is additional. No staged or untracked files; git diff --check clean; legacy llm/jevai.py untouched. Differential from Review17 candidate changes only four admitted paths: ADR0019, classify.py, test_classify.py, test_base_classifier.py.'
        claims:
          applicable: true
          evidence: 'Both Review17 blackboard #231 findings closed in accepted candidate. classify.py:54-66 rejects nonblank-invalid node instructions and validates explicit provider/model with canonical Core validate_model_reference; :85-106 rejects client instructions and revalidates a full ClassificationRequest after injecting C3 instructions, preserving context/options; :145-155 uses C0 default only when model omitted. Compiled-node tests in test_classify.py exercise invalid C3 config before provider I/O, injected-request guard, valid native Jev/OpenAI Decisions and structured Luna routes/default identity, and context preservation. Independently ran new focused tests: 13 passed (config/route), 1 passed (context preservation), 1 passed (fallback-only budget). test_base_classifier.py:746-788 now activates actual GraphRun censor and RunRecorder, exhausts budget, calls gateway.classify with only a structured-capable candidate, asserts ModelBudgetExceededError before provider I/O, one failed attempt and unchanged token/cost totals; gateway.py:1137-1160 enters structured loop and _generate_attempt preflights before model.generate. Build18 focused 105 passed; exact archive 95b37462ae171d55 terminal ordinary pre-push exit0, 4972 passed, 22 marker deselections, zero skips. Architecture router 19, runtime guards, BasedPyright 0 and Ruff/format clean per Build18. C1 profile projection remains explicitly deferred and no provider names enter SDK wire result.'
        concurrency:
          applicable: false
          evidence: This candidate changes classification model dispatch, request validation, and deterministic seam tests. It does not alter task-store concurrency, persistence transaction, locks, or receipt publication. Active GraphRun attempt accounting is explicitly tested on both native and structured-only budget paths.
        project_isolation:
          applicable: false
          evidence: No workspace resolver, linked task profile, filesystem routing, symlink/traversal handling, or cross-project data access changed. Router tenant/token resolution and C0 credential owner path remain intact; C1 node config has no credentials or URL fields.
        administration:
          applicable: false
          evidence: No migration, protected profile, Forge hooks, delivery implementation, or privileged Git behavior changed. Build18 worker r101-review-repair-20261014 differs from independent Review19 worker. Review made no source/test/doc/Git mutation; synthetic candidate and baseline remain immutable.
  decision: pass
  rollup:
    verified_invariants:
    - 'INV-CLASSIFY: The classification contract returns selected, no_match, or uncertain. selected names exactly one ID from the submitted options. The wire and result types name no model provider.'
    - 'INV-CLASSIFIER-HIERARCHY: ModelType.CLASSIFIER and BaseClassifier define non-autoregressive decision models natively without pseudo-text prompt wrapping.'
    - 'INV-CAPABILITY-DISPATCH: platform:classify dynamically routes to configured decision models (TypeSafe Jev, OpenAI Decisions) or structured-output fallbacks based on declared model capabilities.'
    - 'INV-CLASSIFY-OWNERSHIP: Router owns execution, credentials, budgets, and validation. The consumer project owns the candidate set and domain actions.'
    architectural_notes:
    - 'decisions: User Review-Authority decision explicitly approves Contract draft #169 and exactly eleven scope paths: packages/core/src/contextunity/core/sdk/models.py; packages/core/tests/test_classification.py; services/router/src/contextunity/router/modules/models/types.py; registry.py; classifier/fallback.py; classifier/jev.py; classifier/openai.py; invocation_gateway.py (all under that models directory); services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py; services/router/tests/unit/cortex/test_classify.py; docs/adr/0019-classifier-models-and-platform-tool.md. Add optional typed ClassificationRequest.instructions: str|None=None, keep node instructions distinct from context, resolve via classifier_registry and dispatch via ModelInvocationGateway.classify with native JevClassifier/OpenAIDecisionsClassifier priority and capability-compatible StructuredOutputLLMClassifier fallback only when needed. Budget denial/limits must hard-stop fail-closed. C1 profile resolution is explicitly deferred to separate profile-projection work; do not edit generators.py or Core manifest validation. services/router/src/contextunity/router/modules/models/llm/jevai.py is explicitly prohibited: TypeSafe Jev is non-autoregressive native decision classification, existing delivered JevClassifier is authoritative; any compatibility/candidate filtering stays in invocation_gateway.py and classifier/fallback.py. Do not reopen completed base-classifier-runtime. Normal source task Contract revision/scoped sync in isolated classify-tool worktree admits the eleven exact paths; no extra docs/type-boundaries path is authorized by this decision. Independent Review and Forge delivery are required.'
    - 'decisions: The approved Contract #169 and user decision #192 are normalized to the existing owner files: modules/models/registry/types.py and modules/models/registry/main.py, and docs/adr/0019-router-model-hierarchy-providers-and-capability-dispatch.md. The differently transcribed names in #192 do not authorize duplicate registry modules or a duplicate ADR. The coordinator approves this path normalization under the user''s same-owner scope authority. Keep C1 profile projection deferred and do not edit modules/models/llm/jevai.py. Any companion internal file required to implement this existing contract must be admitted by a higher contract_revision and scoped task sync before editing.'
    - 'decisions: Under the user''s same-owner companion scope authority, Contract rev3 may additionally admit services/router/src/contextunity/router/modules/models/llm/openai.py and services/router/tests/models/test_providers.py. The existing OpenAILLM Chat Completions implementation sends json_object and validates JSON; the classifier validates ClassificationResult. Advertise compatibility only for the verified gpt-5.6-luna normal-chat instance, retaining TEXT_GENERATION only for unsupported keys and web-search mode. This preserves the configured model identity and existing wire contract. Do not change BaseLLM default capabilities, legacy llm/jevai.py, or claim provider-side json_schema enforcement. Prove supported actual-model JSON transport, unsupported-model rejection, and web-search rejection. SOL preflight #201 supplies current-source evidence. Sync and new Contract admission must precede source edits.'
    - 'decisions: Contract revision 3 scope normalization decision (English): The accepted classify-tool work will use the existing owner modules, not duplicate or overwrite delivered base-classifier files. The earlier shorthand/proposed Router paths `services/router/src/contextunity/router/modules/models/types.py` and `.../models/registry.py` normalize to the live registry files `services/router/src/contextunity/router/modules/models/registry/types.py` and `.../models/registry/main.py`; the delivered `modules/models/types.py` remains owned by completed base-classifier-runtime. The approved ADR path normalizes to the existing canonical `docs/adr/0019-router-model-hierarchy-providers-and-capability-dispatch.md`; do not create `0019-classifier-models-and-platform-tool.md`. Coordinator-approved same-Router companion adds `services/router/src/contextunity/router/modules/models/llm/openai.py` and `services/router/tests/models/test_providers.py`: only registry-created `openai/gpt-5.6-luna` normal-chat instances may declare structured-output compatibility; arbitrary models and web-search instances remain text-only. This means existing JSON-object request handling plus typed result validation; it does not claim JSON Schema provider enforcement. Keep model identity, no gpt-5.6-luna -> native gpt-6-luna remap, no BaseLLM global capability change, no `llm/jevai.py`, and no C1 profile projection (deferred). Receipts will receive only the source-authorized canonical `receipt.commit` fields before one scoped sync.'
    - 'decisions: Coordinator approves adding services/router/tests/models/test_base_classifier.py as a same-owner companion test path in contract revision 4, under the user''s standing internal-scope authority. Two existing owner tests still expect ModelExhaustedError after budget denial; exact source proves the admitted hard-stop now rethrows ModelBudgetExceededError before another provider call. Amend both oracles to assert direct budget denial, zero fallback calls, exactly one failed attempt, and unchanged post-denial token/cost counters. Preserve the separately sufficiently-budgeted provider/schema exhaustion oracle. This aligns tests with the already approved budget hard-stop invariant and does not alter legacy llm/jevai.py, C1 deferral, provider identity, or public model capability defaults. Update the own milestone task revision and exact scope, perform scoped sync, reacquire gates, and retain/replay valid behavioral Red evidence under the proof policy. Do not relabel obsolete expectation failures as the new behavioral Red.'
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: not_applicable
        paths: accepted
        project_isolation: not_applicable
```

Contract revision 3 adds the provider-neutral optional `ClassificationRequest.instructions` field and routes the C3 node instruction into that field without changing `context`. The Router registry resolves native Jev and OpenAI Decisions candidates by their configured keys and sends them through `ModelInvocationGateway.classify`; C0 credentials, budget enforcement, and fail-closed validation remain Router-owned. A structured-output fallback is eligible only when its concrete model instance declares the capability. The approved OpenAI companion is limited to the registry-created `openai/gpt-5.6-luna` normal-chat instance; its existing JSON-object response mode plus Router typed-result validation is the supported fallback contract. Arbitrary OpenAI models and web-search instances remain text-only, and model identity is preserved.

Contract revision 4 adds owner-level budget regression coverage in
`services/router/tests/models/test_base_classifier.py`. An active GraphRun budget
denial propagates as `ModelBudgetExceededError` before native or structured
fallback provider work, records one failed model attempt, and leaves token and
cost totals unchanged. A separate sufficiently budgeted provider or response
failure remains candidate exhaustion with its underlying `ModelError` cause.

C1 classification-profile projection remains deferred to separate profile-projection work. This task does not alter manifest generators or validation, change `BaseLLM` defaults, edit `modules/models/llm/jevai.py`, or map the Commerce model key to another provider/model.
