---
id: R-001
title: Router manifest domains and toolkit identity
doc_type: contract
repository: contextunity
project: contextunity
status: completed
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
  commit: 3088b18fc4748ebf12b48f16a520a11392de2bef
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
contract_revision: 3
depends_on:
- router-domains
invariants:
- 'INV-TOOLKIT-IDENTITY: A toolkit tool identity is ToolkitName.tool_name.'
scope:
- packages/core/src/contextunity/core/manifest/generators.py
- packages/core/src/contextunity/core/sdk/toolkit.py
- packages/core/src/contextunity/core/sdk/bootstrap/api.py
- packages/core/src/contextunity/core/manifest/helpers.py
- packages/core/src/contextunity/core/manifest/router.py
- packages/core/src/contextunity/core/sdk/bootstrap/helpers.py
- packages/core/src/contextunity/core/sdk/bootstrap/preparation.py
- packages/core/tests/sdk/test_toolkit_identity_contract.py
status: completed
receipt:
  commit: 25d45e4b4ae25a24c2bb0ae6bb94a2f9faba1638
  contract_revision: 3
  passed_at: 2026-10-14T07:26:20.730459019+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest packages/core/tests/sdk/test_toolkit_identity_contract.py -q --tb=line
      exit_code: 0
      tests_passed: 28
      tests_failed: 0
      log: 'Fresh focused proof ran with UV_FROZEN=1 and UV_CACHE_DIR=/tmp/contextunity-uv-cache; exit 0, 28 passed, 0 failed. Final ordinary command UV_FROZEN=1 UV_CACHE_DIR=/tmp/contextunity-uv-cache python3 scripts/test_gate.py pre-push completed exit 0, job shell_608164e1d7282335, archive c884c2f27a65d8e1. Default policy and random seeds. Full counts: 4,996 passed, 22 marker deselections, 0 failures, 0 runtime skips. Core owner suite 1,132 passed; CLI 146; Django 9; Brain 1,115 passed with 4 marker deselected and PDF composition included; Forge 155; Router 1,584 passed with 6 marker deselected; Shield 320 passed with 4 marker deselected; Worker 150; root Django contracts 31; RAG 88 passed with 8 marker deselected; Spatial 1; root 265. Required static/architecture checks exit 0: Ruff Core src/tests; BasedPyright Core and monorepo 0 errors/warnings/notes; architecture conformance 39 passed; Core runtime boundary/security guards passed. Focused typed/lint command also clean. Snapshot baseline e3653d5da52aa35ddb7a3edc27affa49a0629794, diff SHA256 642e2bdc73761a4bd513c7c79705647b9c60b9a1f732787656084ecbe1ba460b, changed paths are the 8 admitted Core paths plus own milestone metadata. Collector ./scripts/collect-llm-context.sh completed; generated docs/contextunity-llm-context/ is ignored. Final git diff --check clean and source file hashes match frozen manifest.'
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Frozen sparse candidate has exactly eight admitted Core production and test paths; all eight blob hashes equal current worktree. Status has only own Forge milestone Contract and receipt metadata beyond those paths. Repair differential versus rejected 54d80cc changes only toolkit.py, bootstrap/api.py, and the admitted seam test. No config, credentials, profiles, neighboring owner files, or generated tracked files changed; git diff --check HEAD clean.
        claims:
          applicable: true
          evidence: 'Contract rev 3 traced through typed validation, bare discovery/filter/overrides, canonical resolver, real ToolRegistry, ArtifactGenerator inventory, Router map, and public bootstrap handlers. Finding #245 closed: duplicate decorated names reject in toolkit.py:165-171 before mutation; differing source callables for one physical key reject in api.py:473-492; equivalent stateful repeated refs dedup by original callable identity. Public negative seams and inherited same-attribute behavior reviewed. Independently reran focused seam: 28 passed. Build10 Core 1132, architecture 39, guards/Ruff/BasedPyright clean. Last-edit ordinary archive c884c2f27a65d8e1 exit 0: 4996 passed, 22 marker deselected, no runtime skips. Post-resolution handler snapshot, explicit handler, executor-off, Django/standalone callers, and P201 signing/runtime/lease path preserved in source and Core tests. Merged milestone P201 election proof remains later.'
        concurrency:
          applicable: true
          evidence: Process-wide registry and graph/node projection preflight all graph candidates before publication. Duplicate decorators fail during discovery; distinct implementation/config/physical collisions, ambiguous bare aliases, and foreign registry collisions reject before ToolRegistry.register; source identity preserves dedup of repeated stateful refs. Handler snapshot is built after registration. No Forge task-store concurrency code changed.
        project_isolation:
          applicable: false
          evidence: No Forge workspace/project resolution, task database, profile path, or Git operation implementation changed. Source and tests remain in one dedicated worktree under admitted Core scope.
        administration:
          applicable: false
          evidence: No Forge schema, migration, profile, hook, or privileged delivery implementation changed. Candidate baseline and snapshot verified read-only; Deliver and merged milestone verification remain pending.
  decision: pass
  rollup:
    verified_invariants:
    - 'INV-MANIFEST-DOMAINS: contextunity.project.yaml parses through typed Router domains. router.config.policy is not a public wrapper.'
    - 'INV-TOOLKIT-IDENTITY: A toolkit tool identity is ToolkitName.tool_name.'
    - 'INV-TOOLKIT-IDENTITY: A toolkit tool identity is ToolkitName.tool_name.'
    architectural_notes:
    - 'decisions: User explicitly approved the proposed R-001 contract and write scope in this turn (''Так, цей контракт і scope''). Canonical identity is ToolkitName.tool_name. Preserve SDK bare discovery and reference-local overrides/exclusions. Accept legacy bare binding only when its alias uniquely identifies a tool; reject an ambiguous bare binding before registry mutation. Add the four approved paths bootstrap/api.py, manifest/helpers.py, manifest/router.py and packages/core/tests/sdk/test_toolkit_identity_contract.py to the original generators.py/toolkit.py scope through normal task admission. Raw federated references without ToolkitRef remain unchanged. Assigned Luna builder r001_identity_contract_build in isolated R001 worktree; no primary-root development or stash changes.'
    - 'decisions: User explicitly approved the revised two-path scope question in this turn: ''Так, додати обидва шляхи''. This supersedes the earlier helpers-only approval and admits exactly packages/core/src/contextunity/core/sdk/bootstrap/helpers.py plus packages/core/src/contextunity/core/sdk/bootstrap/preparation.py to the previously approved six-path R-001 scope. Current-base convergence draft #190 governs preserving delivered P-201 project_runtime, lease/election hook and bootstrap_runtime_loop; public wrapper/inventory/handler tests stay in already admitted test_toolkit_identity_contract.py. Preserve the original dirty R-001 worktree untouched and migrate the intended slice via normal revised source Contract into a clean dedicated successor worktree based on P-201 integrated milestone e3653d5. No stash, history rewrite, primary edits or whole-file replay. Canonical identity and existing approved compatibility policy remain unchanged.'
    - 'decisions: The user approves adding both packages/core/src/contextunity/core/sdk/bootstrap/helpers.py and packages/core/src/contextunity/core/sdk/bootstrap/preparation.py to the toolkit identity contract. Implement in the successor worktree against the integrated P-201 baseline, preserving runtime/election/bootstrap behavior and explicitly supplied custom handlers. Prove public wrappers and the current runtime path in the already admitted toolkit identity seam test. Keep the original dirty worktree preserved. The user now delegates same-owner companion internal/test scope approval to the coordinator; all Forge revision/admission gates remain required.'
    - 'decisions: The independent pre-Review packet contains three required repairs within revision 3 scope: reject conflicting effective configurations for a repeated graph-local canonical toolkit identity before registry or metadata mutation; consume resolved node-local ToolkitRef metadata at the Core bundle generation boundary; prove real handler dispatch for both colliding Alpha/Beta canonical identities. These enforce the admitted identity and bundle caller contract. No Router scope extension is needed. Builder is authorized to perform one consolidated repair wave, then rerun focused/static and final frozen ordinary gates before a new stable candidate and formal independent Review.'
    - 'deferred: Separate Router BrainRead test/process-state defect: full Router collection plus73 selected tests at seed1709893212 fails on unchanged baseline e3653d5 as well as R001 candidate. Warm baseline p95160.269738ms, candidate170.902742ms. Baseline observer archived6cbf257eaf1a12a1 measured generation2GC148.407ms during timed50read test (p95166.0995ms), explaining one failure mechanism. Observer source/evidence #237, qualification #238: no GC disable, pause subtraction, threshold change, test edit or attribution to R001 is authorized. Root retains issue for Router-owner follow-up; it is not part of current Core toolkit identity source repair. Current R001 acceptance remains unchanged: full standard frozen ordinary pre-push must finish0 with target included and no required skips; no alternative acceptance/seed override granted. A later passing standard run does not erase this reproducible seeded baseline defect.'
    - 'deferred: Core toolkit inheritance discovery precedence remains a separate compatibility decision. Current accepted candidate toolkit.py:149-158 traverses reversed(cls.__mro__) and skips already-seen attribute names, so an inherited decorated attribute keeps the parent implementation when a subclass reuses that attribute name. Build10 preserves this existing traversal while rejecting distinct attributes with duplicate public tool names; the inherited same-attribute seam passes. A future Core discovery contract must specify override precedence and consumer compatibility before changing this behavior. R-001 completion evidence covers physical tool identity, duplicate definition rejection, and equivalent reference deduplication.'
    review_summary:
      decision: pass
      contours:
        administration: not_applicable
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: not_applicable
```

#### Toolkit identity contract

The physical identity registered and advertised for a project toolkit method is
`ToolkitName.tool_name`. Keep `@tool` metadata, `FederatedToolkit.discover_tools`
keys, and `ToolkitRef.exclude` and `ToolkitRef.overrides` method keys bare and
backward-compatible. Resolve each toolkit reference and its local filters and
overrides into graph-local logical aliases and physical dispatch IDs.

Legacy bare `federated:<tool_name>` bindings resolve only when the references
in that graph identify one matching toolkit method. An ambiguous bare binding
raises `ToolkitResolutionError` before the process-wide `ToolRegistry`, graph
maps, or node metadata change. Explicit
`federated:<ToolkitName>.<tool_name>` bindings select a colliding method.
Qualified references that do not match a discovered toolkit remain unresolved
for downstream Router handling. A raw bare federated reference with no
`ToolkitRef` remains unchanged.

Plan all candidate physical names before registration. Equivalent repeated refs
may deduplicate. Conflicting toolkit definitions or effective override configs
for one physical name, and a collision with a tool already registered under
that name, fail closed before any registry mutation or Router bundle
publication. The generated `federated_tools` inventory contains the physical
dispatch IDs for resolved toolkit bindings; the logical alias must not appear
as an advertised executable tool unless it has a matching registry handler.

The production path is `register_and_start` through
`_register_and_start_impl`: typed manifest validation, toolkit preflight and
registration, Router bundle generation, and handler dispatch. Cover the public
`bootstrap_django`/`bootstrap_django_compat` preparation path and
`bootstrap_standalone` caller as well. On the Django runtime path, preserve the
P-201 `ProjectRuntime`, executor lease/election, `bootstrap_runtime_loop`,
signing backend and shutdown behavior. Construct the default registry handler
after toolkit registration so both initially empty and pre-populated registries
produce a handler containing the planned canonical IDs. Preserve an explicitly
provided custom handler and the `start_executor=False` behavior.

#### Acceptance and failure cases

- Discover toolkit methods by their existing bare SDK names and preserve
  ref-local exclusion and override lookup.
- Generate and execute canonical qualified IDs for two toolkits with a
  colliding method name. Keep a unique legacy bare binding working.
- Prove that ambiguous bare references, conflicting candidates, and
  pre-existing foreign canonical-name collisions fail before registry or
  publication mutation.
- Prove equivalent repeated references deduplicate, qualified unmatched refs
  remain unresolved, and raw bare refs without toolkit declarations retain
  their existing bundle behavior.
- Compare the exact generated physical inventory with the IDs dispatched by
  the final handler through the public bootstrap callers. Preserve explicit
  custom handlers and executor-off behavior.
- Use a seam test at
  `packages/core/tests/sdk/test_toolkit_identity_contract.py` that enters via
  public bootstrap APIs and uses real manifest validation, toolkit discovery,
  bundle generation, registry, and handler dispatch. Fake only unavailable
  Router/stream ports; do not replace the production preparation or bootstrap
  loops under test.

#### Risk, boundaries, and proof

The process-wide registry and graph/node resolver projection are shared mutable
state. Toolkit ambiguity, candidate inconsistency, and physical-name conflicts
must all be rejected before mutation. Handler creation snapshots the registry,
so ordering it before toolkit resolution can publish an empty or stale
executor. The wrappers must not pass an early snapshot as an explicit custom
handler. P-201 runtime ownership and lease cleanup remain unchanged.

ADR-0002 requires closed typed manifest domains, domain-owned resolution, and a
real production caller. ADR-0003 requires project-owned workloads to execute
through federated BiDi. ADR-0020 keeps the SDK runtime framework-neutral and
preserves single-worker executor election, shared channels, and framework
boundaries.

Contract proof uses a focused seam test against this exact P-201-integrated
baseline and records a nonzero RED exit before implementation. Build proof then
includes the focused seam and affected Core bootstrap tests, the required Core
owner test suite, Ruff, BasedPyright with zero errors or warnings, architecture
conformance, and the final ordinary `python3 scripts/test_gate.py pre-push`
gate on the stabilized tree. Run `./scripts/collect-llm-context.sh` only after
source and contract changes settle; record its generated ignored artifact and
the final worktree status. Do not report skipped required lanes as green.
