---
id: P-201
title: SDK bootstrap and Django client
doc_type: contract
repository: contextunity
project: contextunity
status: completed
owners:
- packages/core/src/contextunity/core/sdk/
- packages/django/
- extensions/commerce/src/contextunity/commerce/
- services/worker/src/contextunity/worker/
invariants:
- 'INV-SDK-SINGLETON-RUNTIME: One process-local SDK runtime per manifest identity with a dedicated event-loop thread, shared channel reuse across requests, and bounded cleanup on close.'
- 'INV-SDK-ELECTION: Exactly one worker process per deployment claims the OS election lock in .contextunity/runtime to publish manifest/secrets/schedules and run BiDi ToolExecutorStream. Non-owners run client-only mode.'
- 'INV-SDK-DJANGO-INTEGRATION: contextunity.django lives in an isolated packages/django package, hooking into standard ASGI lifespan and WSGI post-fork without overriding the host ASGI factory, exposing contextunity_client() with request-scoped auth binding.'
- 'INV-SDK-BOOTSTRAP-COMPATIBILITY: The deprecated bootstrap_django() entrypoint remains framework-neutral and registers through the same process-local _ProjectRuntime-owned event loop and Router transport as the Django integration, without creating a separate cu-bootstrap thread or synchronous Router channel, and preserves existing callers without importing Django into Core.'
depends_on: []
started_at: 2026-10-13T02:23:35+00:00
---

# SDK bootstrap and Django client

## Outcome and purpose

Admit the unified SDK architecture from `H-platform-unified-sdk-bootstrap-and-django-client`.
Core owns the embedded project runtime, process-level executor election, reusable gRPC
transport, while the isolated `packages/django` package exposes `contextunity.django` and `contextunity_client`.
Commerce and Traverse consume this client through their host adapters. Commerce's
current router integration resolves the accessor dynamically; P-201 records the
typed dependency migration after EC-001 releases the shared Commerce owner.

The milestone is reopened for `bidi-wire-digest`. Its three delivered tasks keep
their accepted contract revisions, completed states, and receipts. The additional
task owns the Core SDK and Router transport repair required by Commerce EC-201.

## Previous verified handoff

This evidence covers the three previously completed tasks. A new handoff requires
delivery of `bidi-wire-digest` and fresh milestone verification.

```yaml
handoff:
  completed_at: 2026-10-14T06:23:50.321327337+00:00
  duration: 28h 0m
  commit: 99b33db07874118b587450012b195b04fa4628f5
  verification:
    command: UV_FROZEN=1 UV_CACHE_DIR=/tmp/contextunity-uv-cache python3 scripts/test_gate.py pre-push
    status: passed
    tests_passed: 4973
    tests_failed: 0
```

---

## Tasks in this milestone

### task: bidi-wire-digest

```yaml
task_ref: bidi-wire-digest
target: Hash the transmitted protobuf Struct JSON image for BiDi delivery arguments and results while preserving strict receipt integrity and replay boundaries
proof_policy: seam-test-first
contract_revision: 1
depends_on:
- django-client-bootstrap
- in-process-runtime
- executor-election
invariants:
- 'INV-BIDI-WIRE-DIGEST: Producers hash the actual Struct-decoded JSON image using the existing SHA-256 and sorted-key JSON bytes; receivers require an exact digest match.'
- 'INV-BIDI-INTEGRITY: Project, tenant, tool, delivery, operation, idempotency, executor, deadline, and replay checks remain mandatory; digest normalization never authorizes an additional execution.'
scope:
- packages/core/src/contextunity/core/sdk/streaming/delivery.py
- packages/core/src/contextunity/core/sdk/streaming/bidi.py
- packages/core/tests/test_delivery_wire_digest.py
- packages/core/tests/test_sdk_stream.py
- services/router/src/contextunity/router/service/stream_executors.py
- services/router/tests/unit/test_stream_executors.py
- tests/integration_inproc/core/test_bidi_wire_digest_inproc.py
- docs/architecture/type-boundaries.md
subtasks:
- subtask_ref: numeric-transport-red
  title: Prove the integer-to-float digest mismatch through production BiDi transport before repair
  status: completed
  evidence: 'Independent Contract proof remains authoritative: candidate snapshot 9c6ae11 plus task blackboard evidence map 481 and follow-up 482. Red baseline traversed actual Router and SDK producer sites; 8 failed, 12 passed, 0 skipped, 0 errors, including both input and result integer Struct image digest mismatches and unsafe-integer acceptance.'
- subtask_ref: producer-wire-image
  title: Share strict Struct image projection and use it at both producer hash sites
  status: completed
  evidence: 'project_struct_json_object at packages/core/src/contextunity/core/sdk/streaming/delivery.py:208-245 validates finite object JSON and exact integer bounds, then returns the independent MessageToDict(Struct) image. Router packages at services/router/src/contextunity/router/service/stream_executors.py:189-202 before pending allocation; SDK projects and hashes the returned result at packages/core/src/contextunity/core/sdk/streaming/bidi.py:677-689. Helper unit selection: 13 passed. Registered Ruff + BasedPyright + real-gRPC seam: Ruff clean, BasedPyright 0 errors/0 warnings/0 notes, 20 passed.'
- subtask_ref: transport-integrity-proof
  title: Verify real RPC delivery, tamper rejection, numeric bounds, and unchanged idempotency and authority checks
  status: completed
  evidence: 'Real localhost grpc.aio production seam passed 20/20 with zero skips; SDK and Router owner regressions plus helper passed 47; Core contract/security runtime guards exited 0; architecture conformance passed 39. Final post-edit ordinary gate command UV_FROZEN=1 UV_CACHE_DIR=/tmp/contextunity-uv-cache python3 scripts/test_gate.py pre-push exited 0: 5042 passed across all 12 selected owner lanes, 22 marker deselections, zero skips. Brain ingestion extra was frozen-synced in this worktree with no dependency or lock edits. Final terminal archive da2f306e3bb403da.'
status: completed
receipt:
  commit: 4958504761cbdfa9e546b00b2182b48b4c2655b4
  contract_revision: 1
  passed_at: 2026-10-14T21:48:55.402838440+00:00
  evidence:
    command_proof:
      command: uv run ruff check <paths> && uv run basedpyright --warnings <paths> && uv run --all-packages pytest <path_to_seam_test> -q --tb=line
      exit_code: 0
      tests_passed: 20
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Exact eight admitted blobs match accepted Build snapshot 02a6eec7e485b8d85d23926b95fae2129e236a5b; baseline e2050567ca4129826bd2ca91905824abffae509c, six admitted dirty paths and empty index. Two owner regression modules unchanged. All edits implement projection, seam/helper proof or wire documentation. No profile/hooks/credentials/Forge/Commerce source edits. Required context refresh writes ignored artifacts. BB486-487.
        claims:
          applicable: true
          evidence: 'Current-source proof: delivery.py208-246 helper; manager189-215 projects args before pending and hashes request.args; bidi672-704 projects post-effect result, hashes/transmits same object, caches unknown non-replay-safe error. Strict digest equality and full identity checks unchanged. Real production localhost gRPC/public SDK/Router seam20pass, owner47pass, unit13pass, Core guards exit0, architecture39pass; lint clean and typing0/0/0. ADR0003/0017/0020 complied. R1 marker closed. Build actual command mapping BB484. Graph baseline gap explicitly disclosed; exact source supplies current helper/callers. BB486-487.'
        concurrency:
          applicable: true
          evidence: Unchanged delivery cache lock/identity fencing and manager pending/resume/terminal handling inspected. Same-key duplicate one-effect and conflicting identity/deadline/cancellation regressions pass. No new transaction, lock ordering, revision or receipt persistence code. Reviewer distinct from accepted builder, claim4/contract1, unchanged frozen candidate; Forge lifecycle uses explicit shared DB and assigned root. Adjacent old unauthorized stream tracking leak attributed to untouched auth-before-finally boundary, not new fixture; one-test exclusion control66pass and separate registered lanes pass. Durable deferred BB485.
        project_isolation:
          applicable: true
          evidence: Dedicated WT and real WT-local .venv only; all lifecycle calls explicit --root WT --db shared task DB and claim --worktree WT. Signed ProjectBound and separate tenant checks remain at manager344-357/bidi624-632/mixin200-212; cross-project/tool/tenant and receipt identity/tamper regressions pass. No linked-workspace profile, host, primary, Commerce domain or symlink source involved; no traversal/path-resolution implementation changed.
        administration:
          applicable: true
          evidence: Protected profile and hooks unchanged. Admin baseline e2050567ca4129826bd2ca91905824abffae509c on parent40fb13e05e3718ba706056d4bfb6d7e84813c546 only reopens P201 and admits this repair; previous3 task bodies/revisions/receipts preserved. No schema/migration/Forge implementation edit. Accepted Build ordinary5042pass0fail0skip archive da2f306e3bb403da and exact logical-command/actual-command mapping BB484 verified. Normal auto-commit delivery under same reviewer authority will run hooks and verify parent/receipt; no manual duplicate commit or remote operation. BB483-487.
  decision: pass
  rollup:
    verified_invariants:
    - 'INV-SDK-SINGLETON-RUNTIME: One process-local SDK runtime per manifest identity with a dedicated event-loop thread, shared channel reuse across requests, and bounded cleanup on close.'
    - 'INV-SDK-ELECTION: Exactly one worker process per deployment claims the OS election lock in .contextunity/runtime to publish manifest/secrets/schedules and run BiDi ToolExecutorStream. Non-owners run client-only mode.'
    - 'INV-SDK-DJANGO-INTEGRATION: contextunity.django lives in an isolated packages/django package, hooking into standard ASGI lifespan and WSGI post-fork without overriding the host ASGI factory, exposing contextunity_client() with request-scoped auth binding.'
    - 'INV-SDK-BOOTSTRAP-COMPATIBILITY: The deprecated bootstrap_django() entrypoint remains framework-neutral and registers through the same process-local _ProjectRuntime-owned event loop and Router transport as the Django integration, without creating a separate cu-bootstrap thread or synchronous Router channel, and preserves existing callers without importing Django into Core.'
    - 'INV-BIDI-WIRE-DIGEST: Producers hash the actual Struct-decoded JSON image using the existing SHA-256 and sorted-key JSON bytes; receivers require an exact digest match.'
    - 'INV-BIDI-INTEGRITY: Project, tenant, tool, delivery, operation, idempotency, executor, deadline, and replay checks remain mandatory; digest normalization never authorizes an additional execution.'
    architectural_notes:
    - 'decisions: User-authorized 2026-10-15: reopen P-201 and admit the SDK/Router BiDi numeric wire-digest repair as a separate fourth task. Authoritative manifest: /home/oleksii/ContextUnity/worktrees/commerce-release-update/.worktrees/P201-bidi-wire-digest/docs/milestones/P-201-sdk-django-client.md. Scope has eight paths and three pending subtasks; contract_revision=1, proof_policy=seam-test-first. Run lifecycle commands with --root /home/oleksii/ContextUnity/worktrees/commerce-release-update/.worktrees/P201-bidi-wire-digest --db /home/oleksii/ContextUnity/worktrees/commerce-release-update/.forge/tasks.sqlite, and claim that explicit worktree. CLI milestone listing in this root verifies P-201 active, completion 3/4, new task ready. Primary-root MCP task listing has a source-authority gap because primary remains on its unchanged archived manifest; use the admitted worktree root, do not modify primary. Existing completed task records from django-client-bootstrap onward are byte-identical to the prior archive, including all receipts; prior handoff evidence retained in body and active handoff cleared. Milestone protected owners/invariants/dependencies remain unchanged to preserve accepted receipts; this new task explicitly owns the user-authorized Router transport files through scope and producer/consumer description. Exact worktree source: bidi.py:671-690 hashes pre-wire handler result; stream_executors.py:188-203 hashes pre-wire args and :294-301 strictly verifies decoded result. Primary Forge index is navigation only; live worktree reads supply exact-source evidence. Historical numeric mismatch and producer-only proposal: EC-201 blackboard #349/#350. Runtime gates have not run and no pass or completion is claimed.'
    - 'deferred: {"kind":"pre-existing-router-denial-stream-lifecycle","authority":"Independent current-source Review, approved bounded P201 wire-digest repair. Adjacent findings are recorded under workflow_guidance.review_policy; no scope expansion.","status":"deferred_outside_current_repair","source":[{"path":"services/router/tests/unit/test_stream_executors.py","lines":"405-422","claim":"The unchanged owner test opens the generated ToolExecutorStream on a Router server without the production permission interceptor and intentionally supplies no verified auth context."},{"path":"services/router/src/contextunity/router/service/mixins/stream.py","lines":"61-72,89-96","claim":"track_stream runs before the auth-context None abort; the cleanup try/finally starts after that abort, so untrack_stream is not reached on this existing denial path."},{"path":"services/router/src/contextunity/router/service/stream_executors.py","lines":"82-91,154-162,366-376","claim":"The existing process-local manager retains the unset done Event; drain_all awaits and binds it to a test function loop, and a later function loop cannot await that same Event."},{"path":"tests/integration_inproc/core/test_bidi_wire_digest_inproc.py","lines":"106-112","claim":"The new seam cancellation and drain reaches the retained foreign stream Event. Its own registered streams clean up successfully in the admitted inproc lane."}],"impact":"The unauthenticated stream is denied as intended; retained tracking state can pollute subsequent process-local test loops. The repair does not change the auth-denial handler, stream tracking, or event-loop ownership. The production transport seam uses RouterPermissionInterceptor.","diagnostics":[{"command":"uv run --all-packages pytest tests/integration_inproc/core/test_bidi_wire_digest_inproc.py packages/core/tests/test_delivery_wire_digest.py packages/core/tests/test_sdk_stream.py services/router/tests/unit/test_stream_executors.py -q --tb=line --strict-markers","result":"3 failed, 64 passed, 16 teardown errors","archive":"5397059effde61f9"},{"command":"same explicit four targets with --lf -q --tb=short --strict-markers","result":"4 failed, 63 passed, 15 teardown errors; repeated same retained Event","archive":"99fd0998d0ace291"},{"command":"same four targets with -k ''not test_tool_executor_stream_aborts_unauthenticated_over_generated_grpc_service'' -q --tb=line --strict-markers","result":"66 passed, 1 deselected, 0 errors","archive":"bf789dd8d75089ce"}],"accepted_distinct_lanes":[{"target":"tests/integration_inproc/core/test_bidi_wire_digest_inproc.py","result":"20 passed, 0 failed, 0 skipped, 0 errors","archive":"22c41c05e9a90481"},{"target":"packages/core/tests/test_delivery_wire_digest.py packages/core/tests/test_sdk_stream.py services/router/tests/unit/test_stream_executors.py","result":"47 passed, 0 failed, 0 skipped, 0 errors","archive":"bbbf793c7724ecab"}],"disposition":"Exact-source attribution plus the one-test exclusion control identifies a pre-existing denial-lifecycle defect, not a wire-projection defect or a leak of the new registered seam fixture. Coordinator accepted this disposition. No repair is admitted here; follow-up remains with Router stream lifecycle owner."}'
    review_summary:
      decision: pass
      contours:
        administration: accepted
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: accepted
```

Apply ADR-0003: tools execute inside the project perimeter through federated BiDi
delivery. Apply ADR-0017: signed project binding and tenant checks remain exact.
Apply ADR-0020: reuse the existing project runtime, channel, event loop, and
executor election. Core owns the shared protocol and JSON transport projection;
Router owns request production and receipt verification.

The production path is `StreamExecutorManager.execute` -> `DeliveryRequest` ->
`ContextUnit` protobuf transport -> SDK `_handle_delivery_request` -> project tool
handler -> `FinalDeliveryReceipt` -> protobuf transport ->
`StreamExecutorManager.resolve_receipt` -> caller result or explicit rejection.
Existing federated delivery configuration resolves message and pending budgets,
ACK timeout, resume window, and resume attempts. Preserve those defaults and the
closed `contextunity.tool-delivery/v1` envelope.

The observed defect is a producer hash over a Python integer before protobuf
`Struct` converts it to a floating-point number. A result such as
`{"updated": 1}` reaches the receiver as `{"updated": 1.0}` and strict verification
rejects the unchanged numeric value. Arguments have the same boundary. Record a
behavioral Red with integer arguments and integer handler results through actual
serialization and the production dispatch path. An import failure, a helper-only
test, or a forced assertion does not satisfy Contract.

Own one typed projection helper in Core's existing delivery module. Validate
strict JSON objects, finite numbers, and integer precision before constructing
the actual `Struct`/`MessageToDict` image. Accept integers only within the exact
range `[-2**53, 2**53]`; reject larger integers rather than rounding silently.
Treat booleans separately from integers and test negative zero. Project nested
objects and arrays without mutating the caller's input. Prove the projection is
idempotent under another real protobuf round-trip.

At the Router producer, validate and project arguments before computing
`DeliveryRequest.input_digest`, allocating pending delivery, or enqueueing work.
At the SDK producer, validate and project the handler result before computing
`FinalDeliveryReceipt.result_digest`. Hash each projected object with the existing
`sha256(json_dumps(value, sort_keys=True).encode("utf-8"))` bytes, including the
existing JSON formatting. Send the same projected value in its message.
Receiver verification retains strict equality over the decoded wire object.
Reject tampering and pre-wire numeric digests; accepting alternative hashes or
changing receipt checks is outside this contract.

Invalid arguments fail before handler execution. An invalid result after handler
execution produces the existing explicit error receipt with `effect_state=unknown`
and `replay_safe=false`; it must not claim rollback or retry the effect. Preserve
cache identities, duplicate-request reuse, status/resume semantics, pending
cleanup, message-size limits, and project/tenant/tool authorization. Test that
normalization causes no second handler effect on duplicate delivery. Mixed-version
numeric messages remain fail-closed; protocol negotiation and a v2 envelope are
deferred. Keep model adapters, domain tool results, Commerce graphs, and Forge
implementation outside this task.

Focused proof covers nested counts and identifiers, finite floats, booleans,
nulls, strings, key order, negative zero, safe-integer edges, unsafe integers,
NaN/infinity, and unchanged hash behavior for successful nonnumeric v1 traffic.
Exercise input and result tampering, wrong project/tenant/tool, conflicting
delivery identities, duplicate execution prevention, expired deadlines, and
failure after a side effect. Keep existing SDK and Router regressions enabled.

The transport seam belongs in
`tests/integration_inproc/core/test_bidi_wire_digest_inproc.py` with `integration`
and `inproc` markers. Run a real localhost `grpc.aio` server, generated client,
production Router delivery manager, SDK executor stream, and production protocol
parsers with a deterministic test-owned tool handler. Prove a complete numeric
argument/result exchange and reject a changed result with its original digest.
The fixture owns server/channel/executor teardown. Replace neither transport nor
delivery manager with a fake. No external provider or database is required.

Build uses the approved profile's targeted Ruff, BasedPyright, and focused pytest
command, plus the complete transport seam with zero skips. Run Core contract
boundary guards, SDK stream and Router delivery tests, and the ordinary pre-push
gate before delivery. Record each exact command, exit code, and test counts.
Independent Review checks scope, both producer sites, receiver strictness,
concurrency/replay behavior, and project isolation. Deliver through Forge with
`UV_FROZEN=1`; retain the configured automated commit flow.

Commerce `EC-201:classify-residual` and `EC-201:toolkit-registration` consume this
shared repair. Their full production graph proofs remain Commerce-owned and must
pass after integration; focused SDK success cannot substitute for those proofs.

### task: django-client-bootstrap

```yaml
task_ref: django-client-bootstrap
target: Expose isolated packages/django integration package, typed contextunity_client accessor binding ADR-0017 signed project posture, manifest resolution from CU_MANIFEST_PATH or BASE_DIR, and request-bound auth
proof_policy: seam-test-first
contract_revision: 16
invariants:
- 'INV-DJANGO-TYPING-OWNERSHIP: Every package-owned typing asset for contextunity.django, including any required .pyi, is owned and shipped by packages/django; the monorepo types/django bundle never owns the package contract.'
- 'INV-DJANGO-TYPING-PACKAGE-SURFACE: The installed packages/django distribution resolves its public API without repository-local types/django or stubPath; unrelated third-party stubs remain owned by their consuming modules.'
- 'INV-DJANGO-REQUEST-CREDENTIAL-ISOLATION: Request credentials may be held by a request-scoped client facade or provider for its calls, but never by process-shared runtime state or another request.'
scope:
- packages/django/
- packages/core/src/contextunity/core/sdk/client.py
- packages/core/src/contextunity/core/sdk/bootstrap/preparation.py
- packages/core/src/contextunity/core/sdk/bootstrap/helpers.py
- packages/core/src/contextunity/core/sdk/bootstrap/api.py
- packages/core/src/contextunity/core/sdk/bootstrap/loop.py
- packages/core/src/contextunity/core/sdk/bootstrap/client.py
- packages/core/src/contextunity/core/sdk/clients/router/async_client.py
- packages/core/src/contextunity/core/sdk/streaming/bidi.py
- packages/core/tests/sdk/test_bootstrap_client_auth.py
- packages/core/tests/sdk/test_bootstrap_helpers.py
- packages/core/tests/sdk/test_bootstrap_loop.py
- packages/core/tests/test_sdk_stream.py
- packages/django/tests/
- types/
- extensions/commerce/pyproject.toml
- extensions/commerce/stubs/
- extensions/commerce/src/contextunity/commerce/typing.py
- extensions/commerce/src/contextunity/commerce/drf.py
- extensions/commerce/src/contextunity/commerce/core/django_typing.py
- extensions/commerce/src/contextunity/commerce/core/translations.py
- extensions/commerce/src/contextunity/commerce/harvester/transformers/yml_transformer.py
- extensions/commerce/src/contextunity/commerce/catalogue/admin/mixins.py
- extensions/commerce/src/contextunity/commerce/tasks/harvester.py
- extensions/commerce/src/contextunity/commerce/search/forms.py
- extensions/commerce/src/contextunity/commerce/pim/
- extensions/commerce/tests/
- services/worker/src/contextunity/worker/trace_artifact_archive.py
- services/worker/tests/
- tests/contracts/
- tests/integration_inproc/core/test_django_sdk_client_inproc.py
- tests/test_test_gate.py
- scripts/test_gate.py
- scripts/test_gate_selection.py
- README.md
- docs/testing/type-checking.md
- website/src/content/docs/architecture.md
- website/src/content/docs/quickstart.md
- website/src/content/docs/development/code-quality.md
- infrastructure/ansible/tests/test_security_deployment.py
- pyproject.toml
- uv.lock
- pyrightconfig.json
- forge-mcp.yaml
- .github/workflows/ci.yml
- .gitignore
subtasks:
- subtask_ref: retire-django-typing-bundle
  title: Migrate Django API typing into packages/django; retire types/django and types/ only when installed-package and every affected-consumer check prove they are no longer needed
  status: completed
  evidence: |-
    Deleted all 43 tracked files under types/ (33 .pyi). The supported host boundary is the ContextUnity workspace plus the linked Traverse PIM at /home/oleksii/ContextUnity/projects/traverse/pim/pyproject.toml. That PIM manifest (lines 7-27) depends on contextunity-ext-commerce and declares only path sources for contextunity-ext-commerce and horoshop-admin; it has no types/, stubPath, or mypy_path setting. Root pyrightconfig.json:51 now selects extensions/commerce/stubs, and no Django package API resolves through types/.
    Former .pyi inventory and disposition:
    allauth/account/adapter.pyi, allauth/account/models.pyi, allauth/socialaccount/adapter.pyi, allauth/socialaccount/models.pyi — no consumer in the supported ContextUnity/Traverse boundary; retire.
    boto3/__init__.pyi — Worker trace_artifact_archive.py dynamically imports boto3 and narrows the object with contextunity.core.narrowing.object_attr; no boto3 stub required.
    contextunity/commerce/catalogue/admin/mixins.pyi — Commerce-owned Jazzmin MRO declaration retained at extensions/commerce/stubs/contextunity/commerce/catalogue/admin/mixins.pyi.
    django/contrib/admin/views/decorators.pyi, django/forms/__init__.pyi, django/forms/models.pyi, django/forms/widgets.pyi, django/template/__init__.pyi, django/template/base.pyi, django/template/context.pyi, django/template/library.pyi — the eight Django framework overrides remain owned by Commerce at matching extensions/commerce/stubs/django/... paths; they do not belong in packages/django. Root BasedPyright resolves them through Commerce stubPath.
    environ/__init__.pyi, environ/environ.pyi — Commerce declares django-environ; the current root strict type check passes after removal, so these legacy overrides are not required.
    huey/__init__.pyi, huey/contrib/djhuey/__init__.pyi — retained only at Commerce-owned extensions/commerce/stubs/huey/... paths.
    lxml/__init__.pyi, lxml/etree.pyi — Commerce declares lxml; current root strict type check passes without these legacy overrides.
    oscar/apps/catalogue/abstract_models.pyi, oscar/apps/catalogue/apps.pyi, oscar/apps/catalogue/models.pyi, oscar/apps/catalogue/views.pyi, oscar/apps/partner/abstract_models.pyi, oscar/apps/partner/models.pyi, oscar/core/application.pyi, oscar/core/loading.pyi — no consumer in the supported ContextUnity/Traverse boundary; retire.
    psycopg2/__init__.pyi, psycopg2/extras.pyi — Commerce uses psycopg v3 and no supported-boundary psycopg2 consumer was found; retire.
    python_calamine/__init__.pyi — no consumer in the supported ContextUnity/Traverse boundary; retire.
    rest_framework/decorators.pyi — retained only at Commerce-owned extensions/commerce/stubs/rest_framework/decorators.pyi.
    transliterate/__init__.pyi — Commerce consumer is extensions/commerce/src/contextunity/commerce/core/translations.py; retained only at extensions/commerce/stubs/transliterate/__init__.pyi.
    Installed package proof: P-201 focused run built contextunity_django-0.5.0-py3-none-any.whl, SHA-256 6d3247453cba16d30e1a27419e8ea29ad920a0a57c3a8946dacad397af96288a; py.typed is present. The distribution contract checks the installed wheel without repository source paths.
    Environment and consumer verification: removing the root grid-view-spec editable path source lets the isolated worktree resolve PyPI grid-view-spec==2.1.1; uv sync --all-packages --locked passes. Full uv run --all-packages basedpyright reports 0 errors, 0 warnings, 0 notes. The focused Django/Core/in-process and stale-lock suite reports 48 passed; tests/test_test_gate.py plus scripts/test_gate_selection.py report 38 passed. Ruff over changed P-201 surfaces and git diff --check pass.
status: completed
receipt:
  commit: 38b96a4fd79c1043e7f4fb08eed2de8fe67c7faa
  contract_revision: 16
  passed_at: 2026-10-13T19:00:43.460058273+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest -o "pythonpath=$PWD $PWD/packages/core/src $PWD/packages/django/src $PWD/packages/cli/src $PWD/services/router/src $PWD/services/brain/src $PWD/services/worker/src $PWD/services/shield/src $PWD/extensions/commerce/src $PWD/extensions/commerce/tests" tests/integration_inproc/core/test_django_sdk_client_inproc.py packages/django/tests packages/core/tests/sdk/test_bootstrap_helpers.py packages/core/tests/sdk/test_bootstrap_loop.py packages/core/tests/sdk/test_bootstrap_client_auth.py packages/core/tests/test_sdk_stream.py tests/contracts/test_django_distribution_contract.py infrastructure/ansible/tests/test_security_deployment.py::test_stale_workspace_lock_blocks_export extensions/commerce/tests/test_pim_router_client.py extensions/commerce/tests/test_pim_assistant_turn.py extensions/commerce/tests/test_pim_assistant_runtime_graph.py -q --tb=line
      exit_code: 0
      tests_passed: 68
      tests_failed: 0
      log: |-
        Executed the exact command with UV_FROZEN=1, UV_NO_SYNC=1, and UV_PROJECT_ENVIRONMENT=$PWD/.venv; no CU_PLATFORM_SECRET override. Pytest: 68 passed, 0 failed, one external LangChain PendingDeprecationWarning; exit 0.
        Root BasedPyright: UV_FROZEN=1 UV_NO_SYNC=1 UV_PROJECT_ENVIRONMENT="$PWD/.venv" uv run --all-packages basedpyright --project pyrightconfig.json --warnings -> 0 errors, 0 warnings, 0 notes.
        Ruff check on changed P-201 Python surface -> All checks passed. Ruff format --check on changed surface -> 26 files already formatted; explicit three reviewer paths -> 3 files already formatted.
        git diff --check -> exit 0. uv sync --all-packages --locked -> exit 0, Checked 268 packages. uv lock --check --offline -> exit 0. Commerce tree resolves contextunity-django 0.5.0 and PyPI grid-view-spec 2.1.1.
        Only the three reviewer-named files were reformatted. The additional unchanged Commerce runtime graph test was preserved. Blackboard #80 contains the detailed evidence.
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: 'Exact snapshot delta `git diff --name-status 48bb979 de0faac` contains only three previously rejected hook paths: packages/core/src/contextunity/core/sdk/bootstrap/loop.py, packages/core/src/contextunity/core/sdk/bootstrap/preparation.py, tests/contracts/test_django_distribution_contract.py. All three are in Contract rev16 scope and current file hashes match de0faac blobs. `git diff --check` and snapshot delta check clean; no staged paths. Out-of-scope dirty milestone docs and untracked .forge/index.db remain excluded from snapshot. All 43 tracked `types/` files remain absent.'
        claims:
          applicable: true
          evidence: 'Three-file delta is solely Ruff formatting: blank lines before nested functions, wrapping an unchanged `_log_retry` call, and reflowing unchanged wheel-test assertions/comprehension. No expression, branch, argument, or assertion changed. Prior review-passed Commerce fix remains byte-identical to 48bb979: manifest declares contextunity-django>=0.5.0 and PIM router_client re-exports contextunity.django.contextunity_client, satisfying Contract rev16:209-213. Named in-process real Router auth/bootstrap/lifecycle seam, installed-wheel typing test, and 13 Commerce stubs unchanged. Accepted build #72: 68 passed, zero failed; BasedPyright 0 errors/0 warnings/0 notes; Ruff check and changed-surface format pass.'
        concurrency:
          applicable: true
          evidence: 'Formatting of bootstrap/loop.py changes only whitespace in session-backend nested function and `_log_retry` call. Shared _ProjectRuntime identity/lock, per-call bearer ContextVar reset, lease handoff/release, and stream shutdown are unchanged from review-passed 48bb979 (packages/core/src/contextunity/core/sdk/client.py:58-118,187-205,254-316; bootstrap/api.py:53-90,310-344). Accepted build #72 exercises in-process shared registration/ToolExecutorStream and overlapping request auth.'
        project_isolation:
          applicable: true
          evidence: No project boundary, workspace path, manifest resolution, or auth validation changed in de0faac delta. Django accessor continues signed ProjectBound and key-owner checks before RPC (packages/django/src/contextunity/django/client.py:31-92); Core preparation resolves canonical manifest (bootstrap/preparation.py:54-116, unchanged except blank line at 139). Completed Forge `retire-django-typing-bundle` evidence remains present and types/ absent in candidate.
        administration:
          applicable: true
          evidence: 'Prior deliver rejection was precisely Git pre-commit Ruff format --check on these three paths; accepted build #72 reports all 26 changed Python files formatted plus explicit three paths, Ruff check clean, `git diff --check` clean, locked sync 268 packages and offline lock check exit 0. No Forge profile/config, migration, receipt, or lockfile changes in de0faac delta. Forge task shows Contract rev16, build #72 passed, review worker distinct from builder p201_rev16_format_repair_20261013; delivery remains gated until this review passes.'
  decision: pass
  rollup:
    verified_invariants:
    - 'INV-SDK-SINGLETON-RUNTIME: One process-local SDK runtime per manifest identity with a dedicated event-loop thread, shared channel reuse across requests, and bounded cleanup on close.'
    - 'INV-SDK-ELECTION: Exactly one worker process per deployment claims the OS election lock in .contextunity/runtime to publish manifest/secrets/schedules and run BiDi ToolExecutorStream. Non-owners run client-only mode.'
    - 'INV-SDK-DJANGO-INTEGRATION: contextunity.django lives in an isolated packages/django package, hooking into standard ASGI lifespan and WSGI post-fork without overriding the host ASGI factory, exposing contextunity_client() with request-scoped auth binding.'
    - 'INV-SDK-BOOTSTRAP-COMPATIBILITY: The deprecated bootstrap_django() entrypoint remains framework-neutral and registers through the same process-local _ProjectRuntime-owned event loop and Router transport as the Django integration, without creating a separate cu-bootstrap thread or synchronous Router channel, and preserves existing callers without importing Django into Core.'
    - 'INV-DJANGO-TYPING-OWNERSHIP: Every package-owned typing asset for contextunity.django, including any required .pyi, is owned and shipped by packages/django; the monorepo types/django bundle never owns the package contract.'
    - 'INV-DJANGO-TYPING-PACKAGE-SURFACE: The installed packages/django distribution resolves its public API without repository-local types/django or stubPath; unrelated third-party stubs remain owned by their consuming modules.'
    - 'INV-DJANGO-REQUEST-CREDENTIAL-ISOLATION: Request credentials may be held by a request-scoped client facade or provider for its calls, but never by process-shared runtime state or another request.'
    architectural_notes:
    - 'decisions: {"decision":"P-201 contract revision 5 owns the public typing contract for contextunity.django in packages/django. Retire the monorepo types/django bundle only after replacing required third-party typing coverage and validating installed-package support.","evidence":["Read-only audit found 33 tracked .pyi files and active dependencies in root uv workspace/lock, Pyright config, Forge ownership, CI, deployment workspace checks, scripts, and published host documentation.","The root BasedPyright configuration currently inherits types/django/pyrightconfig.base.json and points consumers at its stubs.","External host repositories were not inspected; public setup guidance is in scope and must move to the installable typed package before retirement.","Commerce source edits are sequenced after commerce/EC-001:catalogue-models."],"disposition":"Added Forge subtask retire-django-typing-bundle. Deletion is a subtask outcome after migration proof, not an assumption that the current directory is already safe to remove."}'
    - 'decisions: {"contract_revision":6,"claim_revision":15,"decision":"The auth seam remains one public Django-to-gRPC test. Its two successful overlapping requests use distinct signed Authorization tokens with distinct caller identities and the same manifest ProjectBound. Separate tampered-signature and valid-other-project tokens must fail before an additional Router RPC. The typing-bundle migration remains a separate pending build subtask with its own acceptance/evidence.","resolved_blockers":["Rev5 token wording ambiguity resolved in rev6.","Separate typing-subtask proof-policy question resolved by independent build acceptance."],"scope_boundary":"No production or type-consumer edits in contract; only the designated auth-seam test, its evidence map, and required .gitignore block."}'
    - 'decisions: User clarification: any public types or package-specific stubs for `contextunity.django` belong inside `packages/django`, not the monorepo `types/django` bundle. Contract rev7 invariants INV-DJANGO-TYPING-OWNERSHIP and INV-DJANGO-TYPING-PACKAGE-SURFACE capture this. Keep consumer-owned third-party stubs with their consumers; Commerce-specific overrides belong to Commerce. The retirement subtask must distinguish package-owned Django contracts from third-party/consumer stubs and may remove `types/` only after installed-package and affected-consumer proof.'
    - 'decisions: User clarified the typing ownership boundary: every typing asset describing the contextunity.django package, including any package-specific .pyi if needed, belongs inside and ships with packages/django. The monorepo types/django bundle must not own the package API contract. Third-party stubs remain with their actual consuming modules; remove types/django and the root types/ directory only after every remaining in-repository and external consumer has a verified disposition. This matches the local P-201 milestone rev11 wording and the typing invariants in Forge rev8. Contract re-admission is still required because Forge sync currently reports AUTHORITY_GAP.'
    - 'decisions: User confirmed the typing ownership decision: because the integration is distributed as `contextunity.django`, any separate declarations needed for its API belong inside and ship with `packages/django`. `types/django` must not own package typing. This is already reflected in local P-201 contract revision 12; it does not justify deleting unrelated third-party stubs until their consumers and hosts are verified.'
    - 'decisions: User confirmed the P-201 typing ownership boundary: contextunity.django owns its public types; any required package-specific .pyi belongs inside and ships with packages/django. Do not place contextunity.django typing in monorepo types/django. Existing Forge invariants INV-DJANGO-TYPING-OWNERSHIP and INV-DJANGO-TYPING-PACKAGE-SURFACE already encode this. The retirement subtask remains in progress because deletion of the broader shared third-party stub inventory is not yet proven safe.'
    - 'decisions: User decision (2026-10-13): do not add Django release tags, alter the release verifier, or add a publish-contextdjango job. Leave `.github/scripts/verify-release-tag.sh` untouched. Continue only runtime unification, Django integration selection/dependency in CI, and the stale Forge workspace marker. Current P-201 contract line 102 still requires the release route; this user decision supersedes that acceptance for implementation authority, but the stored contract must be narrowed/replaced through Forge before claiming the release portion as accepted. No release-scope path expansion or sync is authorized.'
    - 'decisions: User decision recorded: Django release tags, release verifier changes, and a publish-contextdjango job are out of scope and deferred. Do not implement or admit release-scope expansion; do not edit .github/scripts/verify-release-tag.sh or add Django release-tag/publish routes. Continue only P-201 runtime unification, Django integration selection/dependency in CI, and removal of the stale Forge marker. The current milestone acceptance line 102 still contains release-tag/verifier/publish requirements at contract rev12; this decision supersedes that requirement for this repair, but no milestone/contract file or task scope is being changed here. The Forge build gate may still require an authorized contract revision to remove/defer line 102 before final acceptance. No stash or non-scope state touched.'
    - 'decisions: User decision (2026-10-13): P-201 milestone line 102 release route is deferred and excluded from current work. Do not implement release-tag triggers, tag verifier changes, or a publish job. This decision supersedes line 102 for this task; leave release files unchanged. Continue with Django package CI integration selection/dependency and the other accepted P-201 findings.'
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

- Keep Django imports and lifecycle wiring inside the isolated `packages/django` distribution. Register the package in the root uv workspace and Forge ownership map, keep the lockfile current, and expose its source and tests to BasedPyright.
- Resolve the manifest from `CU_MANIFEST_PATH` when configured and otherwise from Django `BASE_DIR`. Attach the integration to standard ASGI lifespan and WSGI post-fork hooks without replacing the host ASGI factory.
- Expose the typed `contextunity_client(request=...)` accessor. Bind each call to the request's verified ADR-0017 project posture. Request credentials may be held by the request-scoped client facade or provider for its calls; prove they never enter process-shared runtime state or another request's calls.
- Keep `contextunity.core.sdk.bootstrap.bootstrap_django()` as a deprecated, framework-neutral compatibility entrypoint. Route registration and BiDi `ToolExecutorStream` through one `_ProjectRuntime`-owned event loop and its reusable async Router transport. For the same canonical manifest identity, prove the legacy entrypoint and Django ASGI startup and WSGI post-fork lifecycle use the same runtime and registration path; with `start_executor=True` for the elected process, do not create a synchronous `grpc.Channel` for Router registration or `ToolExecutorStream`, or start a separate `cu-bootstrap-*` thread. Preserve prompt resolution, tool binding, Shield session and secret handling, schedule registration, and the `start_executor` behavior for the elected process. Keep Django imports and request types out of Core.
- P-201 owns the bootstrap coordinator and shared Router runtime paths in its scope. In `bootstrap.api`, define the optional `claim_executor_lease(*, project_id: str) -> ExecutorLease | None` hook used before any Shield secret write, manifest registration, schedule publication, or executor start. Resolve `contextunity.core.sdk.bootstrap.election` dynamically. Catch `ModuleNotFoundError` only when its missing module is exactly `contextunity.core.sdk.bootstrap.election`; while the sequential election successor is pending, return an owner lease with an idempotent no-op `release()` and bind it to the shared `_ProjectRuntime`. This transitional lease preserves the existing publication path without claiming cross-process election. Errors importing an existing election module or acquiring its lock fail closed. A non-owner (`None`) performs no bootstrap publication and remains client-only. Transfer an acquired election lease to `_ProjectRuntime`; release either lease idempotently after executor shutdown and runtime close. Keep the lease until runtime close when `start_executor=False`.
- Preserve and pass `packages/core/tests/sdk/test_bootstrap_helpers.py::test_bootstrap_django_resolves_loaded_settings_base_dir`. Before production edits after the contract claim, update and run `tests/integration_inproc/core/test_django_sdk_client_inproc.py::test_django_bootstrap_and_lifecycle_share_project_runtime_transport` as the Red-first production-seam test; configure the legacy bootstrap with `start_executor=True` and record pre-implementation exit code 1 when the elected executor opens the synchronous `grpc.Channel` for `ToolExecutorStream`. Exercise the legacy entrypoint, both Django lifecycle adapters, and the public accessor against one manifest with a real in-process Router whose executor stream can be observed and stopped through runtime cleanup. Assert that the executor stream is exercised, there is one `cu-sdk-<project>` runtime and one registration path, no `cu-bootstrap-*` thread or synchronous Router/ToolExecutor channel, and shared runtime cleanup. Keep `packages/core/tests/test_sdk_stream.py` focused coverage for the streaming implementation in this task scope.
- Keep Core ownership sequential and path-disjoint. P-201 owns bootstrap preparation/helpers/API/loop/client, the shared SDK runtime and async Router client, and their focused tests. `in-process-runtime` owns only the sync bridge and its tests; it consumes the completed runtime without editing its loop, bootstrap coordinator, or Router client. The current source exposes no `InProcessTransport`, so it is not part of that successor target. `executor-election` owns only the election module and its tests; it implements the hook contract defined by P-201 without changing `bootstrap.api`. Keep both existing `depends_on` edges; these tasks run sequentially, never concurrently.
- Prove the public Django-to-SDK auth path in `tests/integration_inproc/core/test_django_sdk_client_inproc.py` with the real in-process gRPC server/client lane. Cover overlapping requests with distinct signed `Authorization` tokens carrying different caller identities but the same manifest project binding, shared transport reuse, and rejection of tampered signatures or project mismatches before an RPC is served.
- Keep package tests selectable through the local test gate and CI, including build/type-check coverage. Add the package owner and dispatch target with focused selection coverage in `tests/test_test_gate.py`. The PR integration job that runs the in-process Django auth seam must select `packages/django/**` changes as well as its Core and test dependencies, depend on `build-contextdjango`, and run the seam when those changes are selected.
- Defer Django release tag triggering and detection, tag-version verification, and wheel publication beyond P-201. These release capabilities are not acceptance criteria or delivery gates for this task.
- Keep the repository `.gitignore` Forge protection block consistent with task guidance: `.forge/acdd/**` and `.forge/frameworks/**` remain trackable, followed by the six Forge runtime ignore rules.

#### Subtask: retire the monorepo Django typing bundle

`packages/django` owns and ships the public typing surface for
`contextunity.django`. The former `types/` bundle is a repository-local typing
input, not a published package contract. The supported consumer boundary for
this retirement is the ContextUnity workspace and its linked Traverse PIM
workspace declared in `forge-mcp.yaml`. Traverse PIM depends on the Commerce
package and does not configure or depend on the former `types/` bundle.

`packages/django` exclusively owns the public typing contract for
`contextunity.django`. Ship `py.typed` and add package-owned `.pyi` files only
when a demonstrated public contract cannot be expressed in the Python source.
Include every required typing asset in the installed `contextunity-django`
distribution. Never use the monorepo's `types/django` directory or a
repository-local `stubPath` to resolve this package API.

Treat `types/django` as a legacy inventory of third-party stubs, not as an
owner of Django integration types. Keep the retirement subtask focused on
finding and dispositioning those unrelated stubs and removing their repository
references. Resolve a third-party typing gap through its maintained upstream
package or its actual consuming module; never move an unrelated stub into
`packages/django`.

Commerce-local third-party stubs required by its strict type gate live under
`extensions/commerce/stubs/` and are resolved as Commerce-owned inputs by the
root type configuration. Do not include them in the `contextunity-django`
distribution. Record every former `.pyi` path, upstream module, actual
production or test consumer, active checker configuration, and disposition in
the Forge subtask evidence. The matrix covers Commerce, Worker, the installed
Django distribution, and the linked Traverse PIM configuration. Other
unregistered external projects are outside this repository bundle's support
boundary; do not invent host consumers or retain files for unnamed projects.
Do not keep duplicate shared Huey or DRF stubs after their Commerce-owned copies
are verified.

After consumer-owned replacements are in place, remove `types/django/` and
remove the root `types/` directory when empty. Update the root uv workspace and
lock, Pyright configuration, Forge ownership, CI filters, deployment workspace
assertion, type-checking scripts, and all published host setup guidance that
points at the shared bundle. Document external Django hosts as consumers of the
typed `contextunity-django` distribution and verify its installed package
surface without relying on repository-local source files or `stubPath`. Keep
architecture and type-checking guidance aligned with the actual root and
Commerce type search paths while any separately owned third-party stubs remain.

Start the Commerce consumer edits after `commerce/EC-001:catalogue-models`
completes so the shared Commerce owner is not written concurrently. External
Django hosts consume the installed typed distribution; the repository-local
bundle does not promise support for unregistered host-specific type paths.

Subtask acceptance and evidence:

- The installed `contextunity-django` package is the sole typing authority for
  its public API. No public declaration for `contextunity.django` remains in
  `types/django`, and no consumer resolves that API through the monorepo bundle
  or a repository-local `stubPath`.
- Inventory every former `.pyi` with its upstream module, actual consumer,
  active checker configuration, and disposition in the Forge subtask evidence.
  Move active third-party typing to the consuming module under
  `extensions/commerce/stubs/` or use its maintained upstream typing. Include
  the Worker `boto3`, Commerce `transliterate`, and Jazzmin MRO boundaries.
  Document the supported host boundary as the ContextUnity workspace and linked
  Traverse PIM; remove shared copies that have no consumer in that boundary.
  Delete `types/django/` and the root `types/` directory after all retained
  assets have an owning package.
- List the exact paths of all eight Django API override stubs and verify the
  package API, overrides, Jazzmin typing, and identified Commerce/Worker
  consumers under the root BasedPyright configuration. The Django package's
  `py.typed` marker covers only `contextunity.django`; it does not replace
  Django or third-party stubs.
- After retirement, no active workspace, lock, Pyright, Forge, CI,
  deployment-test, script, or published setup configuration depends on
  `types/django` or `types/`. Contract text may name the removed path to record
  the migration boundary.
- `packages/django` includes its typing metadata in the built distribution, and
  an isolated installed-package check resolves every public API without
  repository source files or `types/django` on `stubPath`. Record the exact
  wheel-build and isolated-install commands, wheel filename and digest,
  inspected typing metadata, type-check command, and their results in the
  P-201 work record; a summary without attributable commands and outputs is
  insufficient.
- Run the focused Django/Core/in-process suite with `UV_FROZEN=1`; run
  BasedPyright in the dedicated task worktree over the installed-package
  consumer, all eight override stubs, Jazzmin typing, and identified
  Commerce/Worker consumers. Require zero typing errors and record any
  environment-only missing-source diagnostic separately from missing imports
  or unresolved types. Verify task-owned surfaces without resolving linked
  projects outside the dedicated worktree.
- The Commerce typing boundary tests and
  `infrastructure/ansible/tests/test_security_deployment.py::test_stale_workspace_lock_blocks_export`
  pass. The stale-lock fixture must stage every declared workspace member,
  including `packages/django/pyproject.toml`, before changing only the lock
  input; prove export fails because the lock is stale, not because a workspace
  member is missing. Record the exact commands and results in the P-201 work record.
- The Commerce runtime's dynamic `contextunity.django` consumer is recognized
  in the dependency contract. After EC-001 releases the shared Commerce owner,
  declare the `contextunity-django` dependency and use its public typing surface
  for the existing router client integration; do not rely only on a dynamic
  import and a locally asserted protocol.
- Review the type-checking and Django host setup docs against
  `pyrightconfig.json`: remove claims that the root checker extends or resolves
  `types/django`, and describe Commerce's `extensions/commerce/stubs/` path.
  `types/django/README.md` and its stub inventory must no longer claim Commerce
  is wired to the shared bundle and must record a disposition for every
  remaining `.pyi` file.

#### Contract evidence

- Public request seam: `contextunity.django.contextunity_client(request=...)` through the SDK's per-call token provider.
- Production auth boundary: signed token verification and exact project binding remain authoritative in Core; tests must send a serialized signed `Authorization` token rather than relying on a pre-attached request token.
- Proof lane: the in-process integration test starts a real localhost gRPC server on an ephemeral port and exercises the public Django accessor. Existing Core bootstrap tests remain focused unit coverage for compatibility and token-provider behavior.

### task: in-process-runtime

```yaml
task_ref: in-process-runtime
target: Bridge synchronous Router streaming through the P-201-owned project runtime with bounded delivery, cancellation, and cleanup while preserving the existing explicit-host stream API
proof_policy: seam-test-first
contract_revision: 7
depends_on:
- django-client-bootstrap
scope:
- packages/core/src/contextunity/core/sdk/streaming/sync_bridge.py
- packages/core/tests/sdk/test_sync_bridge.py
- tests/integration_inproc/core/test_django_sync_client_inproc.py
- packages/core/src/contextunity/core/sdk/client.py
- packages/core/src/contextunity/core/sdk/clients/router/async_client.py
status: completed
receipt:
  commit: 487a1bf88a8bb9d5ac2af153cacd4a4680e3a2cc
  contract_revision: 7
  passed_at: 2026-10-14T04:53:45.483860+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest packages/core/tests/sdk/test_sync_bridge.py tests/integration_inproc/core/test_django_sync_client_inproc.py -q --tb=line --strict-markers -rA
      exit_code: 0
      tests_passed: 10
      tests_failed: 0
      log: 'Focused SDK/runtime proof ran with UV_FROZEN=1 and UV_CACHE_DIR=/tmp/contextunity-uv-cache; exit 0; 10 passed, 0 failed, 0 skipped, 0 deselected. Receipt archive 3214f610de74d9d9. Corrected final tree manifest SHA256 18369b874cd8380068378695b8f7ab7f0c9e5936677f25f81741eecebfd9e20e; tracked diff SHA256 bf4bc0c302e24c2d3bca9d0e7043b4b0e3f372ae1856478af473f02baa174094; baseline 9d2bf07df64e964dee7ac4c8c1117b8893308f83. Final ordinary pre-push command UV_FROZEN=1 UV_CACHE_DIR=/tmp/contextunity-uv-cache python3 scripts/test_gate.py pre-push exited 0 on fresh archive c933cabe7a485388 (archive SHA256 1a8d6f094130314f209cfa5c0180f25bb11ccc4ac141aabe8fe9417342137a92, mtime 2026-10-14 07:48:51 +0300). Per-lane: Core canonical selected owner exit 0 at 100%, exact totals hidden by double-quiet; CLI 146 passed, 0 failed, 0 skipped, 0 deselected; Django package exit 0 with nine green progress dots and quiet summary; Brain 1115 passed, 0 failed, 0 skipped, 4 deselected; Forge 155 passed, 0 failed, 0 skipped, 0 deselected; Router 1584 passed, 0 failed, 0 skipped, 6 deselected; Shield 320 passed, 0 failed, 0 skipped, 4 deselected; Worker 150 passed, 0 failed, 0 skipped, 0 deselected; Commerce 31 passed, 0 failed, 0 skipped, 0 deselected; RAG 88 passed, 0 failed, 0 skipped, 8 deselected; Spatial 1 passed, 0 failed, 0 skipped, 0 deselected; Root 265 passed, 0 failed, 0 skipped, 0 deselected. Supplementary full Core run with addopts override: exit 0, 1104 passed, 0 failed, 0 skipped, 0 deselected. BasedPyright: exit 0, 0 errors/warnings/notes. Ruff check and format check on five admitted paths plus git diff --check: exit 0. Architecture: exit 0, 39 passed, 0 failed, 0 skipped, 0 deselected. Core runtime boundary guards exit 0; quiet output omitted exact totals. collect-llm-context.sh exit 0. The worktree remained frozen through final pre-push. Different-owner Router server cleanup ContextVar error is separately documented; no server change or full server cleanup claim.'
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: Forge task inspect Contract rev7 admits exactly five Core SDK/source/test paths. Synthetic candidate c561acb797d68221a2238c6a33a3e41c2e44c778 has exactly those five paths; `git ls-tree -r` blob IDs a16211c,4c1a2dd,e7bfc4f,179c9e6,bb48242 exactly match `git hash-object` on each current worktree file. HEAD remains baseline 9d2bf07df64e964dee7ac4c8c1117b8893308f83; `git diff --binary | sha256sum` is bf4bc0c302e24c2d3bca9d0e7043b4b0e3f372ae1856478af473f02baa174094; `git diff --check` clean; no staged, generated, profile, credentials, or neighboring project changes. The sole additional dirty milestone document is accepted Contract-rev7 authority metadata, excluded from task candidate snapshot, with rev7 scope/claims and prior task receipt only.
        claims:
          applicable: true
          evidence: 'Contract rev7 lines 308-329 target sync stream through request-bound runtime, bounded delivery/cancellation/cleanup, explicit-host preservation. sync_bridge.py:176-244 bounds heartbeat queue, propagates source failures including CancelledError and closes worker; :259-338 bridges one event per blocking next, closes async source and own explicit-host RouterClient; :341-399 preserves host and client options, rejects their combination. client.py:227-355 bounds runtime data queue at 2 with separate terminal/wake, drains buffered data before terminal, resets bearer :300-326; facade closes runtime iterator :498-515. async_client.py:376-399 retains and cancels the individual gRPC call. Named real seam tests/integration_inproc/core/test_django_sync_client_inproc.py:256-401 uses public Django accessor, signed request, real localhost grpc.aio Router server/interceptor via conftest.py:484-512, continuous graph, read spy, channel tracking; companion :404-550 asserts runtime bound4; :553-676 source error after full queue; :679-803 closes runtime with full queue, drains buffered events and asserts bounded terminal, graph stop and channel shutdown. Unit test_sync_bridge.py covers explicit host, heartbeat bound/close, source errors, upstream cancellation empty/full, and queued worker. Accepted Build claim15 and blackboard #183 report focused 10 passed, full ordinary pre-push exit0, supplementary Core 1104 passed, workspace BasedPyright 0, architecture 39, Ruff/format/diff clean. No reviewer-run tests.'
        concurrency:
          applicable: true
          evidence: _ProjectRuntime per-call pump sets request bearer in its own task and resets in finally (client.py:300-326), so shared _CurrentBearerProvider/client/channel carry no persistent request bearer; caller close cancels pending handoff and only its pump, waits for completion within 2s (:360-384). Separate terminal state avoids error/end deadlock behind a full queue (:228-269,319-355). Heartbeat bridge uses a maxsize=2 queue, cancellation event/lock and pending task callback, bounded worker join (sync_bridge.py:90-147,176-244,311-338). Runtime shutdown cancellation signals a terminal after buffered events; real full-queue runtime-close test :679-803 exercises that interleaving. Aggregate application read cap7, facade cap4, graph stop within 2s, same channel unary follow-up are asserted in real in-process tests. Forge transaction/revision/receipt concurrency criteria are not altered by this SDK task.
        project_isolation:
          applicable: true
          evidence: Runtime identity remains process/manifest/project/Router URL key (client.py:69-75,408-421), and request bearer stays on ContextUnityClient facade plus per-pump ContextVar (client.py:27-39,429-460). The Django request test signs ProjectBound token and observes Router access validator identities through real interceptor/localhost gRPC (inproc test :145-168,201-219,256-401,404-550,679-803). sync_router_stream rejects conflicting host+request client and explicit-host path remains independent (sync_bridge.py:341-399). No task identifier, Forge workspace/profile, symlink, traversal, or cross-project path logic changed by candidate.
        administration:
          applicable: true
          evidence: 'Contract rev7 is Forge-admitted and Build claim15 passed before independent Review claim16; reviewer worker codex-review-p201-inproc-runtime-20261014 differs from accepted builder codex-build-p201-inproc-runtime-20261014. Candidate baseline and five blobs verified exactly; no profile/configuration, migration, schema, lockfile, hook, credential, or protected service edits. Build #183 documents fresh ordinary pre-push archive c933cabe7a485388 exit0, focused 10 passed, workspace BasedPyright 0 and Ruff/format/diff clean; canonical Core/Django double-quiet exact totals correctly left unavailable, supplementary Core 1104 passed. Git delivery commit/receipt is a later Deliver gate and is not claimed at Review. Separate pre-existing Router server ContextVar cleanup ValueError, logged under #179 and source agent.py:326 -> runtime_scope.py:31 -> run_cache.py:46, remains outside P201 scope and is not asserted fixed.'
  decision: pass
  rollup:
    verified_invariants:
    - 'INV-SDK-SINGLETON-RUNTIME: One process-local SDK runtime per manifest identity with a dedicated event-loop thread, shared channel reuse across requests, and bounded cleanup on close.'
    - 'INV-SDK-ELECTION: Exactly one worker process per deployment claims the OS election lock in .contextunity/runtime to publish manifest/secrets/schedules and run BiDi ToolExecutorStream. Non-owners run client-only mode.'
    - 'INV-SDK-DJANGO-INTEGRATION: contextunity.django lives in an isolated packages/django package, hooking into standard ASGI lifespan and WSGI post-fork without overriding the host ASGI factory, exposing contextunity_client() with request-scoped auth binding.'
    - 'INV-SDK-BOOTSTRAP-COMPATIBILITY: The deprecated bootstrap_django() entrypoint remains framework-neutral and registers through the same process-local _ProjectRuntime-owned event loop and Router transport as the Django integration, without creating a separate cu-bootstrap thread or synchronous Router channel, and preserves existing callers without importing Django into Core.'
    architectural_notes:
    - 'decisions: RESOLVED FOR CONTRACT AUTHORING (blocker #123): Coordinator independently verified the assigned `.worktrees/P201-in-process-runtime` document is the 344-line admitted milestone source; its in-process-runtime task at lines 310-319 is contract rev6 and matches Forge task_manage inspect (target, proof_policy, dependency, and exact three scope paths). Its frontmatter line 17 contains the accepted strong INV-SDK-BOOTSTRAP-COMPATIBILITY (_ProjectRuntime-owned event loop and Router transport; no separate cu-bootstrap thread or synchronous Router channel) matching claim revision 11 applicable_invariants. The primary-root draft is older (224 lines, task rev4) and `milestone show` resolves stale root task data. Do not copy/sync primary milestone docs or change metadata. Contract authoring may proceed from claim revision 11/rev6.'
    - 'deferred: Deferred Router-owned cleanup defect (outside contextunity/P-201:in-process-runtime Contract rev7 five-file scope): corrected real-gRPC focused archive 3214f610de74d9d9 captures stream cancellation/async-generator athrow followed by `ValueError: Token ... was created in a different Context`. Committed server path `services/router/src/contextunity/router/service/mixins/execution/agent.py:276-328` warns on access/provenance reset and calls `reset_execution_scope` at :326; `services/router/src/contextunity/router/service/mixins/execution/runtime_scope.py:29-31` reaches `services/router/src/contextunity/router/cortex/brain_reads/run_cache.py:40-46`, where `ContextVar.reset` raises across contexts. Server sources were unchanged by the P-201 SDK candidate. Accepted P-201 proof establishes client bounded reads, graph stop, per-call cancellation, bearer isolation and shared-channel reuse; it does not establish clean Router server context cleanup. Route a separate Router owner task/authority for this defect; no P-201 scope expansion or claim that it is fixed.'
    review_summary:
      decision: pass
      contours:
        administration: accepted
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: accepted
```

The production seam is `tests/integration_inproc/core/test_django_sync_client_inproc.py::test_sync_router_stream_reuses_request_runtime`. It uses the request-bound Django accessor and a real localhost gRPC server to prove transport reuse, bounded stream delivery, cancellation, and runtime cleanup.

Cancellation crosses the synchronous bridge, `ContextUnityClient`, `_ProjectRuntime`, and the `RouterClient` gRPC stream. `ContextUnityClient.stream_agent` closes its runtime iterator when its facade closes. `_ProjectRuntime.stream_agent` bounds its handoff queue to two events, cancels and awaits only the per-call pump, releases any pending handoff, and resets the request-bound bearer on every exit. `RouterClient.stream_agent` retains and cancels its individual gRPC call on early close. Per-stream cleanup keeps the shared project runtime and channel available for later calls, preserves source-error propagation, and retains the explicit-host `sync_router_stream` contract.

The in-process proof exercises both two-event handoff queues through the heartbeat worker. A forwarding spy counts events yielded by the real `RouterClient.stream_agent` while the sync consumer is paused. The aggregate application-read limit is seven events: one consumed event, two bridge-queued events, one bridge item blocked on handoff, two runtime-queued events, and one runtime item blocked on handoff. Closing the iterator must stop the server graph within two seconds and permit a follow-up unary call through the same single channel. Use typed, task-owned test fixtures and helpers; do not unwrap plugin fixtures or import private fixture helpers.

### task: executor-election

```yaml
task_ref: executor-election
target: Implement the typed runtime directory and OS-backed executor lease consumed by the P-201 bootstrap API hook so one process publishes bootstrap state and runs the BiDi executor while non-owners remain client-only
proof_policy: seam-test-first
contract_revision: 7
depends_on:
- in-process-runtime
scope:
- packages/core/src/contextunity/core/sdk/bootstrap/election.py
- packages/core/tests/sdk/test_election.py
- packages/core/src/contextunity/core/config/models.py
- packages/core/src/contextunity/core/config/factory.py
- packages/core/tests/test_config.py
- tests/integration/test_sdk_executor_election_process.py
status: completed
receipt:
  commit: f9138f2dd78bb350f21936c29aa2125be202c205
  contract_revision: 7
  passed_at: 2026-10-14T05:55:30.288336951+00:00
  evidence:
    command_proof:
      command: uv run --all-packages pytest packages/core/tests/test_config.py packages/core/tests/sdk/test_election.py tests/integration/test_sdk_executor_election_process.py -q --tb=line --strict-markers
      exit_code: 0
      tests_passed: 26
      tests_failed: 0
  review:
    review_proof:
      decision: pass
      contours:
        paths:
          applicable: true
          evidence: 'Forge task rev7 admits six source/test paths. Synthetic candidate f49d2d699a09dee502976a5eddafb78ff0de2e46 contains exactly those six; each git ls-tree blob ID matches git hash-object of its current worktree file. Git status shows only those six plus own P-201 milestone Contract metadata: rev6-to-7 scope/acceptance and corrected previously accepted in-process-runtime receipt full SHA. HEAD remains e3653d5da52aa35ddb7a3edc27affa49a0629794; no staged, generated, profile, credential, lockfile, or neighboring project files; git diff --check clean.'
        claims:
          applicable: true
          evidence: 'Admitted rev7 milestone lines 380-443 requires centralized sdk_runtime_dir default/override, nonblocking project OS lease before publication, client-only loser, owner lifetime, release/death reacquisition, and real process proof. models.py:205-208,271-277 defines Path default and rejects empty configured path; factory.py:77-80,135-143 maps CU_SDK_RUNTIME_DIR and preserves YAML/default for empty env; test_config.py:101-116,210-228 covers default/YAML/env/reset/empty. election.py:20-111 validates project ID, resolves absolute configured directory, creates SHA256 project lock name, acquires LOCK_EX|LOCK_NB, handles contention as None, fails closed on other errors, and retains fd in lease until idempotent release. Existing public api.py:310-344 claims before bootstrap_runtime_loop/start_bootstrap, returns on loser, releases on start failure; existing client.py:135-164,177-196,386-422 owns lease through bootstrap stop and closes in finally. Root integration test_sdk_executor_election_process.py:87-170 invokes real register_and_start(project_runtime=...) in child processes, and :225-388 proves one same-project owner, different-project independence, configured lock placement, release/reacquire, and owner death. Reviewer independently ran that exact process module: 2 passed in 10.26s. Build #222 records focused 26 passed; final ordinary pre-push archive ec63e04c9c4d4f82 exit0, Brain 1115 passed/0 skipped, root 265 passed, types/Ruff/format clean. Earlier archive be3cbe1f30c555f7 had required fitz skip and is explicitly superseded after frozen ingestion-extra environment repair and exact PDF 1 pass.'
        concurrency:
          applicable: true
          evidence: election.py:48-68 registers at-fork handlers around active lease set/lock; child closes inherited descriptors without LOCK_UN, preventing it from unlocking parent or pinning ownership after owner death. claim_executor_lease:90-110 serializes process-local opens, uses kernel nonblocking flock for competing processes, closes losing descriptors, and retains winning fd; release:20-47 is idempotent and closes owner fd after unlock. Process test :243-304 gates simultaneous same-project contenders and later reacquisition; :311-388 holds fork child alive, proves concurrent loser while owner lives and successor winner after owner termination. Existing runtime close releases only after stopping bootstrap (client.py:397-413). Forge revision/receipt transaction mechanisms are unchanged by this SDK candidate.
        project_isolation:
          applicable: true
          evidence: Election key derives from exact project_id SHA256 and runtime_dir from centralized get_core_config().sdk_runtime_dir.expanduser().resolve() (election.py:84-91); distinct project files can be owned independently. Public process test :225-278 asserts same-project exclusion, other-project ownership, and every lock path inside configured absolute per-test directory; child sets CU_SDK_RUNTIME_DIR before resetting Core config at :96-103. Empty project identity raises ValueError before filesystem mutation (:81-82); path creation/open errors propagate fail closed. No Forge workspace/project identifiers or profile path resolution changed by this task.
        administration:
          applicable: true
          evidence: 'Independent reviewer claim13 worker codex-review-p201-executor-election-proof-20261014 differs from accepted Build12 worker codex-build-p201-executor-election-20261014. Contract rev7 accepted before Build; candidate six blobs and baseline verified. No migration, profile, schema, credential, Git hook, or protected service edit. Own milestone doc contains only admitted task amendment and canonical prior receipt SHA correction. Final Build #222 records ordinary gate archive ec63e04c9c4d4f82 exit0 with no required skip, plus types0/Ruff/format/diff clean; reviewer focused process test 2 passed and worktree status unchanged. Delivery commit, hook, and landed receipt remain Deliver-stage work and are not claimed here.'
  decision: pass
  rollup:
    verified_invariants:
    - 'INV-SDK-SINGLETON-RUNTIME: One process-local SDK runtime per manifest identity with a dedicated event-loop thread, shared channel reuse across requests, and bounded cleanup on close.'
    - 'INV-SDK-ELECTION: Exactly one worker process per deployment claims the OS election lock in .contextunity/runtime to publish manifest/secrets/schedules and run BiDi ToolExecutorStream. Non-owners run client-only mode.'
    - 'INV-SDK-DJANGO-INTEGRATION: contextunity.django lives in an isolated packages/django package, hooking into standard ASGI lifespan and WSGI post-fork without overriding the host ASGI factory, exposing contextunity_client() with request-scoped auth binding.'
    - 'INV-SDK-BOOTSTRAP-COMPATIBILITY: The deprecated bootstrap_django() entrypoint remains framework-neutral and registers through the same process-local _ProjectRuntime-owned event loop and Router transport as the Django integration, without creating a separate cu-bootstrap thread or synchronous Router channel, and preserves existing callers without importing Django into Core.'
    architectural_notes: []
    review_summary:
      decision: pass
      contours:
        administration: accepted
        claims: accepted
        concurrency: accepted
        paths: accepted
        project_isolation: accepted
```

Add `SharedConfig.sdk_runtime_dir: Path`, defaulting to `.contextunity/runtime`,
and map `CU_SDK_RUNTIME_DIR` through `SHARED_ENV_MAPPINGS`. The centralized
config test proves the default, YAML resolution, non-empty environment
precedence, reset behavior, and that an empty environment value leaves the
configured/default path in effect. Reject an empty configured path. Election
code reads `get_core_config().sdk_runtime_dir`; it does not read environment
variables directly.

Implement `claim_executor_lease(*, project_id: str) -> ExecutorLease | None` for
the existing `register_and_start(project_runtime=...)` path in
`bootstrap/api.py`. Resolve the configured runtime directory to an absolute
path, isolate lock identity by project, and hold an OS-backed nonblocking lock
handle for the lease lifetime. A winner enters bootstrap publication and the
BiDi executor path. A same-project loser remains client-only and performs no
publication or executor start. Different projects acquire independently.
Runtime-directory creation or lock errors fail closed through the existing
bootstrap failure path.

The shared `_ProjectRuntime` owns the lease until its executor has stopped and
releases it idempotently on close. A failed bootstrap task retains its lease
until runtime close, matching the current lifecycle. After owner release or
process death, a later acquisition can own the same project. A live non-owner
is not automatically promoted by this one-shot bootstrap call; any automatic
promotion remains a separate host/runtime orchestration contract.

The Core unit tests prove configured-path resolution, idempotent release, and
fail-closed directory errors. The root `integration` test exercises the public
`register_and_start(project_runtime=...)` winner/loser behavior in real child
processes and uses bounded IPC barriers to prove same-project exclusion,
different-project acquisition, lock-path placement, release and owner-death
cleanup, and that a fork child cannot claim or release its parent's lease.
Register an at-fork child handler that closes each inherited
lease descriptor without issuing `LOCK_UN`, because the duplicated descriptor
references the parent's shared open-file-description. Keep the fork child alive
while proving that owner death releases the lock; this catches an inherited
descriptor pinning the election. Set the child runtime-directory environment
before resolving or resetting its Core config cache, and assert that the
acquired lock path is inside the absolute per-test temporary runtime directory.
Mark the root process proof `integration` and run it explicitly under the
repository's process-test lane; it must not depend on Router, Redis, Docker, or
other live services.

Record the red seam proof, focused Core config/unit/process results, and the
ordinary required gates in the P-201 task work record. Preserve ADR-0020's
`.contextunity/runtime` default and explicit `CU_SDK_RUNTIME_DIR` override;
do not change the existing bootstrap API or host lifecycle paths in this task.
