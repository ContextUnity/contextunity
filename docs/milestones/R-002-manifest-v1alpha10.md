---
id: R-002
title: Router manifest v1alpha10, standalone tools, and direct execution
doc_type: contract
repository: contextunity
project: contextunity
status: in_progress
owners:
- packages/core/src/contextunity/core/manifest/
- services/router/src/contextunity/router/service/
invariants:
- 'INV-MANIFEST-V1ALPHA10: contextunity.project.yaml supports apiVersion contextunity/v1alpha10 with direct typed domains. router.config.policy is strictly forbidden.'
- 'INV-STANDALONE-TOOLS: router.tools declares direct tools without requiring an artificial router.graph.'
- 'INV-MODEL-POOLS-SCHEMA: router.config.model_pools declares named candidate pools with strategy (fallback, first_win, parallel) and per-model secret_ref and settings.'
- 'INV-EXECUTE-TOOL: RouterService provides ExecuteTool RPC for direct tool invocation with tenant clamping, token attenuation, and provenance tracking.'
depends_on:
- R-001
started_at: 2026-10-16T22:15:00+00:00
---

# Router manifest v1alpha10, standalone tools, and direct execution

## Outcome and purpose

Admit `v1alpha10` manifest schema, model pools specification, and the standalone tool execution model in ContextUnity Core, Router, and Commerce.
Prior iterations (`v1alpha8`) required constructing an artificial `router.graph` with nodes, edges, and verdict configurations even when a project only required executing a single platform or federated tool (such as discrete SKU classification).

Traverse's project manifest migration is separate Traverse-owned work and is deferred from this ContextUnity milestone.

This milestone delivers:
1. Purge of obsolete wrappers (`policy:`, duplicate `secrets:`, `rlm_bulk_matcher`) and alignment of manifest models in `packages/core` with ContextUnity Commerce usage.
2. Direct standalone tools via `router.tools:` in the manifest, making `router.graph:` optional when only tools are used.
3. Named model pools (`router.config.model_pools`) with execution strategies (`fallback`, `first_win`, `parallel`) and per-candidate `secret_ref` and `settings`.
4. First-class `ExecuteTool` RPC in `router.proto` and Router service with tenant clamping, SPOT token attenuation, dynamic caller config/prompts, and provenance tracking.

---

## Tasks in this milestone

### task: manifest-model-sync

```yaml
task_ref: manifest-model-sync
target: Synchronize manifest models in packages/core and ContextUnity Commerce to canonical format, purging obsolete wrappers (policy, duplicate secrets, rlm_bulk_matcher)
proof_policy: seam-test-first
contract_revision: 5
scope:
- packages/core/src/contextunity/core/manifest/
- packages/core/src/contextunity/core/manifest/router.py
- packages/core/src/contextunity/core/manifest/models.py
- packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml
- packages/core/tests/manifest/
- extensions/commerce/contextunity.project.yaml
- extensions/commerce/contextunity.project.yaml.example
- extensions/commerce/README.md
- extensions/commerce/tests/test_commerce_manifest.py
- services/router/README.md
- services/router/src/contextunity/router/cortex/builder.py
- services/router/src/contextunity/router/cortex/compiler/templates/rlm_bulk_matcher.yaml
- services/router/tests/unit/cortex/test_compiler_builder.py
status: completed
receipt:
  contract_revision: 5
  passed_at: 2026-10-18T16:09:09.062418993+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest packages/core/tests/manifest packages/core/tests/test_config.py packages/core/tests/sdk tests/integration_inproc/test_runtime_manifest_contract.py extensions/rag/tests/unit/test_rag_config.py extensions/commerce/tests/test_commerce_manifest.py extensions/commerce/tests/test_classification_manifest.py services/router/tests/unit/cortex/test_compiler_builder.py -q --tb=line --strict-markers
      exit_code: 0
      tests_passed: 211
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Same frozen Task1 rev5 snapshot 5b001af was re-reviewed after the last delivery rejection. 21 files remain admitted; no Task1-scoped drift from snapshot, and only the two accepted formatting changes differ from earlier snapshot 2e60d02.
        claims:
          applicable: true
          evidence: Production and focused tests still cover manifest compatibility, typed knowledge_domains, strict policy rejection, Commerce standalone tool declaration, and removal of the RLM builtin. Build proof rev22 records 211 passed; Ruff format/check, Task1-scope BasedPyright, and diff check pass.
        concurrency:
          applicable: true
          evidence: Task2 staged changes are separate; Task1 scope matches its snapshot and no stale mutation occurred. Failed delivery hook was due Task2 test collection, outside Task1.
        project_isolation:
          applicable: true
          evidence: Snapshot contains ContextUnity-owned files only. Traverse remains explicitly deferred by contract rev5, and Commerce keeps project identity.
        administration:
          applicable: true
          evidence: Review worker is distinct from accepted builder r002-manifest-builder-root-delivery-isolation. No Forge profile/receipt configuration changes in candidate; delivery remains Forge-managed.
  decision: pass
  rollup:
    verified_invariants:
    - 'INV-MANIFEST-V1ALPHA10: contextunity.project.yaml supports apiVersion contextunity/v1alpha10 with direct typed domains. router.config.policy is strictly forbidden.'
    - 'INV-STANDALONE-TOOLS: router.tools declares direct tools without requiring an artificial router.graph.'
    - 'INV-MODEL-POOLS-SCHEMA: router.config.model_pools declares named candidate pools with strategy (fallback, first_win, parallel) and per-model secret_ref and settings.'
    - 'INV-EXECUTE-TOOL: RouterService provides ExecuteTool RPC for direct tool invocation with tenant clamping, token attenuation, and provenance tracking.'
    architectural_notes:
    - 'deferred: User directed the work to stop at ContextUnity and explicitly declined creation of a Traverse task/worktree or edits to Traverse''s manifest and tests. Defer projects/traverse/contextunity.project.yaml migration to Traverse-owned work; do not claim it was validated in R-002 ContextUnity scope.'
    review_summary:
      decision: pass
      contours:
        administration: accepted
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: accepted
```

#### Contract and acceptance criteria

- All manifest schemas in `packages/core/src/contextunity/core/manifest/` parse and validate real canonical manifests without requiring or tolerating legacy `router.config.policy`.
- `RouterConfigSection` in `packages/core/src/contextunity/core/manifest/router.py` strictly adheres to `INV-MANIFEST-V1ALPHA10`: direct typed fields (`models`, `models_ref`, `classification`, `allowed_tools`, `prompts_ref`, `memory`, `conductor`, `verdict`).
- Remove obsolete templates (including the `rlm_bulk_matcher` YAML template and its public graph-builder registration), and duplicate `secrets` groups across project manifests.
- Reject attempts to build the removed `rlm_bulk_matcher` graph and verify this failure in the public graph-builder test.
- Update the Router and Commerce package guides to describe the supported templates and standalone classifier tool without references to the removed `rlm_bulk_matcher` or `commerce_matcher` graph wrappers.
- Ensure `extensions/commerce/contextunity.project.yaml` passes `ContextUnityProject.model_validate()` cleanly. Traverse manifest migration and validation are deferred to Traverse-owned work and are outside this ContextUnity task.

---

### task: router-execute-tool

```yaml
task_ref: router-execute-tool
target: Add ExecuteTool RPC to router.proto, implement ToolExecutionMixin in Router service, support router.tools in manifest, and migrate Commerce classification to ExecuteTool
proof_policy: seam-test-first
contract_revision: 6
scope:
- packages/core/protos/router.proto
- packages/core/src/contextunity/core/router_pb2.py
- packages/core/src/contextunity/core/router_pb2_grpc.py
- packages/core/src/contextunity/core/router_pb2.pyi
- packages/core/src/contextunity/core/router_pb2_grpc.pyi
- packages/core/src/contextunity/core/sdk/clients/router/async_client.py
- packages/core/src/contextunity/core/manifest/router.py
- packages/core/src/contextunity/core/manifest/generators.py
- packages/core/src/contextunity/core/permissions/constants.py
- packages/core/src/contextunity/core/permissions/inheritance.py
- services/router/src/contextunity/router/core/config/main.py
- services/router/src/contextunity/router/core/config/providers.py
- services/router/src/contextunity/router/service/mixins/execution/tool.py
- services/router/src/contextunity/router/service/mixins/execution/__init__.py
- services/router/src/contextunity/router/service/mixins/registration.py
- services/router/src/contextunity/router/service/registration_projection.py
- services/router/src/contextunity/router/service/registration_bundle_validation.py
- services/router/src/contextunity/router/service/registration_hash_replay.py
- services/router/src/contextunity/router/service/interceptors.py
- services/router/src/contextunity/router/service/payloads.py
- services/router/src/contextunity/router/cortex/types/project.py
- services/router/src/contextunity/router/cortex/compiler/node_executors/platform.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py
- services/router/src/contextunity/router/modules/models/registry/main.py
- services/router/tests/unit/test_execute_tool.py
- services/router/tests/unit/test_registration_hash_replay.py
- services/router/tests/unit/cortex/test_classify.py
- services/router/tests/test_interceptors.py
- extensions/commerce/tests/test_classification_manifest.py
- extensions/commerce/src/contextunity/commerce/modules/matcher/classification_client.py
- extensions/commerce/tests/test_commerce_matcher_sdk_inproc.py
- extensions/commerce/tests/test_matcher_adapter.py
status: completed
receipt:
  contract_revision: 6
  passed_at: 2026-10-18T16:51:15.309195236+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest services/router/tests/unit/test_execute_tool.py services/router/tests/unit/test_registration_hash_replay.py services/router/tests/unit/cortex/test_classify.py services/router/tests/test_interceptors.py services/router/tests/unit/cortex/test_platform_tools_router.py services/router/tests/unit/cortex/test_platform_tools_services.py extensions/commerce/tests/test_classification_manifest.py extensions/commerce/tests/test_commerce_matcher_sdk_inproc.py extensions/commerce/tests/test_matcher_adapter.py -q --tb=line --strict-markers
      exit_code: 0
      tests_passed: 102
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: 34/34 snapshot files admitted; live scoped diff from snapshot is empty; five-file repair delta is admitted; unrelated drafts excluded.
        claims:
          applicable: true
          evidence: Full current Commerce manifest/toolkits exercised over authenticated RegisterManifest→SDK ExecuteTool; only candidate creation/gateway are stubbed. Asserts model, secret ref, capacity, and result. Caller credential override fails closed. Permission expectations match router:execute_tool.
        concurrency:
          applicable: true
          evidence: Per-request token/provenance/execution scope reset preserved; no task-store or receipt code changed. Prior registration persistence exposure predates this task.
        project_isolation:
          applicable: true
          evidence: Token-derived tenant, project binding/intersection, declared tool, and system-owned state checks preserved.
        administration:
          applicable: true
          evidence: ExecuteTool permission remains separate from ExecuteNode; no Forge profile, migration, receipt, or Git hook paths changed.
  decision: pass
  rollup:
    verified_invariants:
    - 'INV-MANIFEST-V1ALPHA10: contextunity.project.yaml supports apiVersion contextunity/v1alpha10 with direct typed domains. router.config.policy is strictly forbidden.'
    - 'INV-STANDALONE-TOOLS: router.tools declares direct tools without requiring an artificial router.graph.'
    - 'INV-MODEL-POOLS-SCHEMA: router.config.model_pools declares named candidate pools with strategy (fallback, first_win, parallel) and per-model secret_ref and settings.'
    - 'INV-EXECUTE-TOOL: RouterService provides ExecuteTool RPC for direct tool invocation with tenant clamping, token attenuation, and provenance tracking.'
    architectural_notes:
    - 'deferred: {"owner":"R-102","decision":"ExecuteTool response provenance is part of R-002. Brain RunRecorder/TerminalTraceSnapshot persistence remains deferred to R-102.","evidence":"ADR-0021 describes durable trace parity; docs/milestones/R-102-model-execution-engine.md explicitly lists first-class ExecuteTool integration into the Brain Durable Execution Trace pipeline as deliverable 7 and declares depends_on R-002.","boundary":"R-002 build proves authenticated ExecuteTool RPC, tenant/project clamp, manifest registration, tool response envelope, and response provenance. It does not claim Brain durable trace persistence.","artifact":"/tmp/r002-router-execute-tool-evidence-map.md"}'
    - 'decisions: {"decision":"Keep SubQ provider implementation in R-102 ownership; do not copy its already-delivered provider task into this R-002 candidate.","rationale":"R-002''s current-manifest production seam must be tested, while R-102 owns services/router/src/contextunity/router/modules/models/classifier/subq.py and registry/types.py. The in-process R-002 proof will register the unmodified Commerce manifest, traverse authenticated ExecuteTool and actual platform classify dispatch, and replace only provider candidate creation/model gateway at the external invocation seam. It will assert subq/classifier, SUBQ_API_KEY and max_choice_criteria=255. R-102 provider integration remains a separate delivered task.","scope_extension":"Added the two Router platform registration tests because the full pre-push run showed they still expected router:execute for the now-distinct router:execute_tool scope."}'
    review_summary:
      decision: pass
      contours:
        administration: accepted
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: accepted
```

#### Contract and acceptance criteria

- `router.proto` defines `rpc ExecuteTool(ContextUnit) returns (ContextUnit)` with payload `{ tool_name, payload (alias input accepted), config?, metadata? }`.
- `RouterService` implements `ToolExecutionMixin`:
  - Derives `tenant_id` from the caller's SPOT `ContextToken`.
  - Injects `__token__` into tool execution state to ensure downstream authentication and tenant isolation.
  - Enforces `router:execute_tool` (or parent `router:execute`) permission without leaking `router:execute_node`.
  - Enforces tenant isolation fail-closed if tenant has no authorized project binding.
  - Resolves tool from `PlatformToolRegistry`.
  - Dynamically merges caller-supplied `config` (instructions, model override) over manifest defaults.
  - Resolves `model_secret_ref` and passes `shield_key_name=config.model_secret_ref` to candidate instantiation (`create_classification_candidates`), ensuring declared credentials reach provider authorization.
  - `RouterConfig.subq` maps `SUBQ_API_KEY` and `CU_ROUTER_SUBQ_API_KEY` consistently across runtime configurations.
  - Enforces fail-closed pool confinement: if a tool references a `pool`, but `model_pools` is empty or contains no candidates, `ExecuteTool` raises `ConfigurationError` immediately.
  - Enforces fail-closed model pin confinement: validates that the effective merged model does not conflict with `pinned_model` declared in the manifest.
  - Forwards `max_choice_criteria=config.max_choice_criteria` from tool execution through `_invoke_classification` to API adapters.
  - `ClassifyConfig` accepts `model_secret_ref` and validates integral-float `max_choice_criteria` while strictly rejecting boolean values.
  - Replay hash validation fails closed unless project is strictly standalone tools only (`is_standalone_tools_only=True`).
  - Tracks execution in provenance (`tool:<tool_name>`).
  - Returns `{ output, tool_name, execution_ms, provenance }`.
- Test suite synchronization:
  - `services/router/tests/unit/cortex/test_classify.py` confirms dynamic client-supplied instructions are accepted.
  - `extensions/commerce/tests/test_classification_manifest.py` verifies standalone `matcher_classify` tool declaration in the project manifest instead of obsolete `commerce_matcher` graph.
  - `RouterClassificationClient` calls `RouterClient.execute_tool` with `tool_name="matcher_classify"` and the typed request under `classification_request`; it validates `output.classification_result` against the request and maps Router or response failures to `RouterClassificationError`.
  - `extensions/commerce/tests/test_commerce_matcher_sdk_inproc.py` registers the current Commerce manifest and exercises `matcher_classify` through the authenticated ExecuteTool gRPC seam.
  - `extensions/commerce/tests/test_matcher_adapter.py` verifies the client sends the standalone tool binding and preserves the bounded typed answer space.
  - `test_execute_tool_nested_config_preserves_model_keys` tests non-empty payload options, proving mutation sensitivity for top-level key preservation.
- `RouterSection` in `packages/core/src/contextunity/core/manifest/router.py` supports:
  - `tools: dict[str, RouterToolConfig] | None = None`
  - `graph: dict[str, RouterGraph] | None = None` (optional when `tools` are present).
- `RouterClient` in SDK provides `execute_tool(tool_name, payload, config=None, metadata=None)`.

## Deferred work

Traverse's `contextunity.project.yaml` migration to `v1alpha10` remains owned by the Traverse repository. The user directed this work to stop at ContextUnity, so this milestone does not modify or validate Traverse files.
