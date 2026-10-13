---
id: R-001
title: Router manifest domains and toolkit identity
doc_type: contract
repository: contextunity
project: contextunity
status: active
owners:
- packages/core/src/contextunity/core/manifest/
invariants:
- 'INV-MANIFEST-DOMAINS: contextunity.project.yaml parses through typed Router domains. router.config.policy is not a public wrapper.'
- 'INV-TOOLKIT-IDENTITY: A toolkit tool identity is ToolkitName.tool_name.'
depends_on: []
started_at: 2026-10-13T03:22:43+00:00
---

# Router manifest domains and toolkit identity

## Outcome and purpose

Admit the manifest plan `H-platform-manifest-v1alpha8-config-shape` for the commerce release.
Core owns the typed project manifest. Router consumes the generated bundle. Observability decommission and operator exporter profiles stay in that plan until a later slice.

## Tasks in this milestone

### task: router-domains

```yaml
task_ref: router-domains
target: Parse Router manifest domains as typed fields and reject the public router.config.policy wrapper
proof_policy: seam-test-first
contract_revision: 5
scope:
- packages/core/src/contextunity/core/manifest/
- packages/core/src/contextunity/core/sdk/config.py
- packages/core/tests/manifest/test_policy_contract.py
- packages/core/tests/manifest/test_models.py
- packages/core/tests/manifest/test_router_classification.py
- packages/core/tests/sdk/test_bootstrap_loop.py
- packages/core/tests/test_config.py
- services/router/src/contextunity/router/conductor/resolve.py
- services/router/tests/unit/conductor/test_cost_aware_runtime.py
- services/router/tests/unit/test_service_contracts.py
- services/router/tests/unit/cortex/test_cp1_compiler_invariants_regression.py
- extensions/commerce/contextunity.project.yaml
- extensions/commerce/contextunity.project.yaml.example
- extensions/commerce/tests/test_commerce_manifest.py
- extensions/commerce/tests/test_commerce_matcher_sdk_inproc.py
- extensions/rag/contextunity.project.yaml
- tests/fixtures/phase3/runtime_manifest.yaml
- docs/architecture/manifest-v1alpha8-migration.md
- .gitignore
status: completed
receipt:
  contract_revision: 5
  passed_at: 2026-10-13T04:40:58.656912001+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest packages/core/tests/manifest/test_policy_contract.py packages/core/tests/manifest/test_models.py packages/core/tests/manifest/test_router_classification.py packages/core/tests/sdk/test_bootstrap_loop.py packages/core/tests/test_config.py services/router/tests/unit/conductor/test_cost_aware_runtime.py services/router/tests/unit/test_service_contracts.py services/router/tests/unit/cortex/test_cp1_compiler_invariants_regression.py extensions/commerce/tests/test_commerce_manifest.py extensions/commerce/tests/test_commerce_matcher_sdk_inproc.py -m 'not integration and not integration_live and not slow' -q --tb=line --strict-markers --timeout=60
      exit_code: 0
      tests_passed: 92
      tests_failed: 0
      log: 'Contract-scoped Core, Router, and Commerce tests passed: 92 passed, 1 deselected, 5 strict expected xfails, 1 external LangChain deprecation warning. The complete ordinary owner gate also completed with exit 0. Ruff/check-format and BasedPyright passed for all 19 candidate Python files; BasedPyright reported 0 errors, 0 warnings, 0 notes. git diff --check passed.'
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Inspected the complete 26-file sparse candidate snapshot 9863eba and rev5 delta 66575a1..9863eba. All candidate files match contract rev5 allowed scope (Core manifest/SDK and tests, Router consumer tests, Commerce/RAG manifests and tests, migration guide, .gitignore). The rev5 delta touches only test_models.py, test_router_classification.py, test_bootstrap_loop.py and test_config.py. .gitignore removes only obsolete .forge/*.db* and retains five negations plus six prescribed runtime rules. git diff --check is clean; no staged files. Concurrent P-201, R-101 and Commerce files in live worktree, and generated .forge/index.db, are outside the snapshot and not R-001 candidate content.
        claims:
          applicable: true
          evidence: RouterConfigSection in packages/core/src/contextunity/core/manifest/router.py:733-760 owns direct typed models/models_ref/allowed_tools/prompts_ref/memory/conductor/verdict; RouterManifestModel extra=forbid rejects policy wrapper and validator rejects both/neither model source. Core SDK bootstrap/api.py:180-223 validates real manifest, resolves secrets and generates/registers bundle; sdk/config.py:224-241 reads direct models. ArtifactGenerator generators.py:178-213 projects direct fields to unchanged internal bundle.policy with default/fallback keys. Router registration_projection.py:102-125 retains RegisteredProjectConfig.policy and conductor/resolve.py:76-118 retains C0/C1 pin precedence. Core test_policy_contract.py:26-78 covers typed domains and rejection, test_models.py:121-155 and 262-314 cover secrets, generation, model source failure; Router and Commerce tests exercise registered projection and in-process RegisterManifest/RouterClient. Rev5 fixture updates in bootstrap_loop.py:89-97 and test_config.py:69-75 preserve original behavior using direct fields. Classification test fixtures use direct models_ref and five strict expected-xfails preserve separate R-101 red contract without runtime changes. Builder evidence records 92 targeted pass, one deselected, five strict xfails, ordinary complete owner gate exit 0, Ruff/format and BasedPyright clean.
        concurrency:
          applicable: false
          evidence: R-001 changes pure manifest parsing, synchronous bundle construction and fixture/tests; no transaction, revision, lock, async shared-state or Forge task-store implementation was changed. Existing Router registration/Redis paths remain untouched. Snapshot and claim revisions are fenced by Forge task claim 23 against build snapshot 9863eba and baseline cbe26db.
        project_isolation:
          applicable: true
          evidence: The only public configuration changes are project manifest router.config fields; RouterConductorConfig still rejects C1 models_catalog_path while resolve_conductor_policy keeps the operator-only C0 catalog (resolve.py:92-118). Bootstrap validates ContextUnityProject before registering. Commerce, RAG and Core manifest examples migrate only their own model fields, with no profile, credential, neighbor repository or path-traversal change in candidate. Concurrent worktree changes are excluded by the sparse R-001 snapshot.
        administration:
          applicable: true
          evidence: No migration, Forge profile, task-store or privileged delivery implementation changed. .gitignore:102-112 retains .forge/acdd/frameworks tracking negations and precisely six runtime rules while removing obsolete .forge/*.db*. Build claim rev22 and review claim rev23 are bound to contract rev5 and candidate 9863eba87c41777980f96be8cd054da7e76bde44 with baseline cbe26dbfcda03f9f42ef92b0cb52680e4727c1bd. Delivery hook/receipt outcome remains for the deliver gate; reviewer did not commit, mutate files or invoke tests.
  decision: pass
  rollup:
    verified_invariants:
    - 'INV-MANIFEST-DOMAINS: contextunity.project.yaml parses through typed Router domains. router.config.policy is not a public wrapper.'
    - 'INV-TOOLKIT-IDENTITY: A toolkit tool identity is ToolkitName.tool_name.'
    architectural_notes:
    - 'decisions: Coordinator clarified that the `.gitignore` workflow warning is outside R-001''s admitted scope and is centralized under P-201. Keep `.gitignore` unchanged for R-001; proceed with the contract gate using only the admitted Core manifest test path.'
    - 'decisions: Contract rev3 explicitly adds `.gitignore` to allowed_write_scope and acceptance, superseding the rev1/rev2 notes that the warning was out of scope. I will remove only the obsolete `.forge/*.db*` rule so the retained tracking exceptions are followed by the six specified runtime rules.'
    - 'deferred: R-101 classification seam is pre-existing in the R-001 rev4 contract snapshot 0b5d35a and unchanged in R-001 build snapshot 76d084d: packages/core/tests/manifest/test_models.py:579-637 expects router.config.classification, while R-001''s RouterConfigSection intentionally has no classification field. Build proof records this one R-101 test deselected (33 Core passed, 35 Router passed, 4 Commerce passed). Classification implementation and its red seam remain owned by contextunity/R-101; this is not an R-001 defect or authority to widen its public manifest fields.'
    review_summary:
      decision: pass
      contours:
        administration: accepted
        claims: accepted
        concurrency: not_applicable
        paths: accepted
        project_isolation: accepted
```

#### Contract and acceptance criteria

- The public Router project configuration uses direct typed fields under
  `router.config`: `models` or `models_ref`, `allowed_tools`, `prompts_ref`,
  `memory`, `conductor`, and `verdict`. Preserve the existing exactly-one
  model-source rule and reject the legacy `router.config.policy` wrapper.
- Keep the schema closed and domain-owned under ADR-0002: invalid or unknown
  config fails validation, and project configuration does not widen deployment
  authority or bypass the existing resolver precedence.
- Update Core generation and the Core SDK config resolver to read the direct
  typed fields. Preserve the generated model, fallback, prompt, and
  allowed-tool behavior for existing supported configurations.
- Keep the Router registration bundle and Redis payload as the existing
  normalized internal projection. `RegisteredProjectConfig.policy` is not the
  public `router.config.policy` wrapper. The conductor resolver continues to
  consume that internal projection and preserve C0/C1 precedence; its pinned
  model source is the public `router.config.models.llm.pinned_model` field.
  Keep registration and Redis-restore behavior unchanged in this slice.
- Migrate all in-scope manifests, fixtures, Commerce/RAG examples, and tests to
  the direct shape. Update the v1alpha8 migration guide to describe the public
  schema and its failure behavior.
- Migrate the Core bootstrap-loop and shared config test fixtures that still
  construct the retired `router.config.policy` wrapper. Keep the R-101
  classification profile tests as strict expected failures until that separate
  contract adds the typed `router.config.classification` domain; their
  manifest fixtures must use the current direct Router config shape.
- Prove acceptance and rejection through the admitted Core manifest and Router
  consumer suites, including rejection of the old wrapper and invalid
  model-source combinations.
- Keep the final Forge block in `.gitignore` aligned with task guidance: retain
  the `.forge/`, `acdd/`, and `frameworks/` negations, then end the file with
  the six runtime rules for SQLite, lock, log, JSONL, task, and checkpoint
  files. Remove the obsolete `.forge/*.db*` rule.

### task: toolkit-identity

```yaml
task_ref: toolkit-identity
target: Project toolkit tools as ToolkitName.tool_name through bundle generation
proof_policy: seam-test-first
depends_on:
  - router-domains
scope:
  - packages/core/src/contextunity/core/manifest/generators.py
  - packages/core/src/contextunity/core/sdk/toolkit.py
```
