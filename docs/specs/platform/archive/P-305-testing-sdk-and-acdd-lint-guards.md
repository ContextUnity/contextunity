---
id: P-305
title: Core Testing SDK (contextunity.core.testing) and Extension Inheritance Proof
doc_type: contract
status: completed
services:
- core
release: '0.14'
owners:
- packages/core/src/contextunity/core/testing/
- packages/core/tests/
- tests/integration_inproc/
- tests/contracts/
- docs/adr/
- docs/architecture/testing-standards.md
- TESTS.md
depends_on:
- P-306
invariants:
- INV-TEST-EXTENSION-SDK-BOUNDARY
- INV-TEST-CANONICAL-FIXTURES
closure:
  status: completed
  closed_at: 2026-12-26T06:37:15.890Z
  target_base: main
  target_base_commit: 277308f2da6ad52cfc68d4e369b8eacd3cf28015
  task_receipts:
    core-testing-builders:
      run_id: P-305-20261225194529-3686065-1
      node_cursor: root:core-testing-builders.deliver
      gate_id: deliver
      worker_id: reviewer1-p305-builders
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 9300cbc1164f8cd49056e730ae7836268dcffef0
      committed_oid: 51abfde31af21469ab420d7b8f37d271be53eab9
      accepted_at: 2026-12-25T21:03:33.447Z
      need_proofs:
        core-testing-builders.build:
          check_results:
          - domain: code
            check: seam
            passed: true
            summary: 'code.seam reached packages/core/src/contextunity/core/testing/bundle.py::packages.core.src.contextunity.core.testing.bundle.ManifestBundleBuilder in 1 hop(s): packages/core/tests/test_testing_builders.py::packages.core.tests.test_testing_builders._INPUTS.anonymous@22:27 -> packages/core/src/contextunity/core/testing/bundle.py::packages.core.src.contextunity.core.testing.bundle.ManifestBundleBuilder'
            diagnostics: []
            execution_digest_salt: index_generation=6d4ef636981b9b2f9bc62c9552f63be8d4eb0e38617b2d466913ee3b38ab3aea;live_files_digest=5a478aad8470f673993a620a23be2c93882d965588b3992b99a89ba181c46111
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (41 warning(s), 100 rule(s) evaluated)
            diagnostics:
            - '[edit_pulse.new_file] packages/core/src/contextunity/core/testing/__init__.py:1 — new file absent at the baseline'
            - '[edit_pulse.new_file] packages/core/src/contextunity/core/testing/bundle.py:1 — new file absent at the baseline'
            - '[edit_pulse.new_file] packages/core/src/contextunity/core/testing/traces.py:1 — new file absent at the baseline'
            - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/testing/traces.py:75 — new public callable `terminal_trace`'
            - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/testing/traces.py:102 — new public callable `terminal_trace_with_artifact_user`'
            - '[xray.cochange] untouched sibling ''services/router/tests/models/test_base_classifier.py'' relates to ''tests/integration_inproc/router/harness.py'' (7 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/router/tests/models/test_classifier_budget.py'' relates to ''tests/integration_inproc/router/harness.py'' (6 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/router/tests/unit/models/test_budget.py'' relates to ''tests/integration_inproc/router/harness.py'' (6 shared commits/callees)'
            execution_digest_salt: index_generation=cde71ad3edf359e802f81d24460195eb381281b76dd56058c511da2732fd82cf;live_files_digest=74e55fc59701f55665249a1cc9dd1939ac00f50e8cee93ee7c4418a1eaf54d55
      rollup:
        verified_invariants:
          applicable:
          - INV-TEST-EXTENSION-SDK-BOUNDARY
          - INV-TEST-CANONICAL-FIXTURES
          verified: []
    core-testing-project-auth:
      run_id: P-305-20261225194529-3686065-1
      node_cursor: root:core-testing-project-auth.deliver
      gate_id: deliver
      worker_id: reviewer4-p305-auth
      claim_revision: 1
      contract_revision: 1
      candidate_tree: b340b7f76df8f4a7302574def2a82cd74a66ada4
      committed_oid: 12311ee3cb966544847da825237ce3292a209b6f
      accepted_at: 2026-12-26T05:12:20.702Z
      need_proofs:
        core-testing-project-auth.build:
          check_results:
          - domain: code
            check: seam
            passed: true
            summary: 'code.seam reached packages/core/src/contextunity/core/testing/auth.py::packages.core.src.contextunity.core.testing.auth.project_auth in 1 hop(s): packages/core/tests/test_testing_auth.py::packages.core.tests.test_testing_auth.test_project_auth_restores_identity_and_backend.enter -> packages/core/src/contextunity/core/testing/auth.py::packages.core.src.contextunity.core.testing.auth.project_auth'
            diagnostics: []
            execution_digest_salt: index_generation=82224ac1af6133518809b88ab728674ecdceccb592780e1a2a98652d16232cf8;live_files_digest=9ecb545f2d4c70ec6cbea9b224de2c163b3444be96bdbbae5aafb95fca511e29
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (43 warning(s), 100 rule(s) evaluated)
            diagnostics:
            - '[edit_pulse.new_file] packages/core/src/contextunity/core/testing/auth.py:1 — new file absent at the baseline'
            - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/testing/auth.py:30 — new public callable `project_auth`'
            - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/testing/auth.py:59 — new public callable `mint_project_token`'
            - '[xray.cochange] untouched sibling ''tests/integration/router/registration_support.py'' relates to ''tests/integration_inproc/router_registration_push_support.py'' (5 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/conftest.py'' relates to ''tests/integration_inproc/router_registration_push_support.py'' (5 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/router/harness.py'' relates to ''tests/integration_inproc/router_registration_push_support.py'' (5 shared commits/callees)'
            execution_digest_salt: index_generation=6d82a7095635ea6d09ebbbf34295321573638fa66abf9c648c988897bef2bff5;live_files_digest=b67496522b4b0733ea7c0d7aa33c4bc2b314c95f2ea0927bd6223677a4078f0d
      rollup:
        verified_invariants:
          applicable:
          - INV-TEST-EXTENSION-SDK-BOUNDARY
          - INV-TEST-CANONICAL-FIXTURES
          verified: []
    extension-inheritance-proof-and-docs:
      run_id: P-305-20261225194529-3686065-1
      node_cursor: root:extension-inheritance-proof-and-docs.deliver
      gate_id: deliver
      worker_id: reviewer1-p305-docs
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 4911dcce852eed803ace2e7a543c5bf536684516
      committed_oid: b78fff1a8be438627d65df9f8c21def233981729
      accepted_at: 2026-12-26T05:34:23.396Z
      need_proofs:
        extension-inheritance-proof-and-docs.build:
          check_results:
          - domain: code
            check: seam
            passed: true
            summary: 'code.seam: pure test/type/const scope covered by matching test target'
            diagnostics: []
            execution_digest_salt: index_generation=0813f11606f6ef37e1170f0d7b9e81efb611b31810407bc438bb67d63328b6c4;live_files_digest=f5f2f8828504833f916039c9bb8d55795eb31df8d935307d8c9c58becad1154c
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (29 warning(s), 100 rule(s) evaluated)
            diagnostics:
            - '[xray.cochange] untouched sibling ''docs/milestones/P-306-inproc-legacy-test-migration-and-ratchet-burn-down.md'' relates to ''docs/adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md'' (3 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/contracts/test_architecture_testing_boundaries.py'' relates to ''TESTS.md'' (3 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''docs/adr/0019-router-model-hierarchy-providers-and-capability-dispatch.md'' relates to ''docs/adr/index.md'' (2 shared commits/callees)'
            execution_digest_salt: index_generation=c19937562341cf85c6bbdd40993ed2b0de6e1b90fa508f07dae11d7e8a9d8d50;live_files_digest=da58fd5e13efb3b094dbd0aff4370b45d3219c728f8f69aa262b4c9c4302a5b2
      rollup:
        verified_invariants:
          applicable:
          - INV-TEST-EXTENSION-SDK-BOUNDARY
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-TEST-EXTENSION-SDK-BOUNDARY
      - INV-TEST-CANONICAL-FIXTURES
      - INV-TEST-HARNESS-ASSERTION-INTEGRITY
      verified: []
    decisions:
    - |-
      {"title":"P-305 architectural decisions","adr":["ADR-0025"],"decisions":[
      "D1 layout: contextunity.core.testing is a regular package of small modules (registration bundle builder, terminal trace factories, project auth context, loopback Router) with an explicit __init__ export list. It imports neither pytest nor services; DEFAULT_PROJECT_ID, DEFAULT_TENANT_ID and DEFAULT_GRAPH_KEY move with the builder and tests/integration_inproc/router/harness.py re-exports them.",
      "D2 authentication: the loopback server reuses Core ServicePermissionInterceptor, authorize, resolve_token_tenant, manifest tenant resolvers, grpc error decorators and parse_unit/make_response. No second token verifier. It gets an explicit SharedConfig (platform secret, Redis disabled) and posture PRODUCTION_NO_SHIELD; local_mode is never set. The revocation hook answers not-revoked because there is no revocation store (is_token_revoked otherwise rejects every minted token without Redis).",
      "D3 RegisterManifest: the interceptor lets an unauthenticated RegisterManifest reach the servicer without an auth context; the servicer is the guard and raises SecurityError, as the Router does. Missing, forged and expired identity give PERMISSION_DENIED with error-code SECURITY_ERROR; for the three execution RPCs they give UNAUTHENTICATED. Confirmed for RegisterManifest and ExecuteTool in a scratch spike over real gRPC.",
      "D4 execution: the project comes from the selector or the token binding, must be registered in the harness, must equal ProjectBound, and the single token tenant must be in the registered allowed_tenants, all before a handler runs.",
      "D5 lifecycle: async context manager on the caller's running loop; RouterClient is async only. No thread-hosted loop.",
      "D6 restoration: the auth context restores the exact earlier signing backend, all four identity fields and auth contextvar, not a reset. Nesting is LIFO.",
      "D7 drift: a scenario table in tests/integration_inproc/core/ runs against RouterHarness and LoopbackRouterHarness and compares gRPC status and error-code, and compares permission entries with Router RPC_PERMISSION_MAP. Core never imports Router.",
      "D8 wheel proof: build from a temporary copy without build isolation, install without dependencies into a temporary target, expose only the Core dependency closure plus pytest and pytest-asyncio, start the interpreter without site processing. Measured offline in seconds."
      ]}
    - |-
      {
       "title": "P-305 architectural decisions, revision 2 (supersedes 181 where it differs; answers finding 183)",
       "adr": [
        "ADR-0025"
       ],
       "decisions": [
        "Kept from 181: D1, D3, D5, D6, D8. D2 changes: posture is chosen per registered project, not fixed to PRODUCTION_NO_SHIELD. D4 changes: check order is per RPC as listed in the blueprint; agent RPCs never take the project from the token binding.",
        "R1 Shield, preferred design chosen: the auth context signs Ed25519 session tokens for a Shield project; the harness serves GetProjectPublicKey on loopback and verifies through build_verifier_backend. Spike over real gRPC, same rows on RouterHarness: session accepted; HMAC, forged and expired refused with identical status and error-code on both. No private Core access, no Core production change.",
        "R2 session verifier cache: random kid per context, no global clear.",
        "R3 unit read scopes are checked with TokenBuilder.verify_unit_access on all execution RPCs.",
        "R4 trace:write is enforced after the handler, INTERNAL/TRACE_PERSISTENCE_UNAVAILABLE. Confirmed on RouterHarness for ExecuteAgent and StreamAgent, including that it replaces a graph failure.",
        "R5 tool and graph handlers must state required_scopes. The platform: prefix does not discriminate, because every ExecuteTool target is a platform tool. New finding: real graph nodes also need caller scopes (shield:secrets:read, privacy:*), else PERMISSION_DENIED.",
        "R6 overlapping auth contexts from different tasks are refused before state changes; nesting in one task stays LIFO.",
        "R7 named differences: No token revocation: a revoked token is accepted; No Shield input guard on agent input; No secret or prompt storage and no session token issuance in Shield: the auth context signs session tokens itself, the endpoint serves only the public key; No graph, node, model or pool validation at registration; No quota or budget enforcement, no trace storage (trace:write is checked, nothing is stored), no protected model-I/O capture rule; Tool scopes are the ones the test states at handler registration, not verified against the Router platform registry; Graph node scopes (for example shield:secrets:read, privacy:*, tool scopes) are the ones the test states at handler registration, not derived from the graph; Platform registry membership, pool existence and tool config or input schemas are not checked; Auth posture follows each registered project. The Router posture on execution RPCs is per process, so a project without Shield is refused there with HMAC when that Router runs with Shield.",
        "R8 parity wraps the Router default resolve_graph and swaps only the runnable, with an injected terminal writer.",
        "R9 budget of the second task is 880 production lines, estimate. It exceeds 500: coordinator decision needed, split proposed (auth, session signing, key endpoint and interceptor 400; registration, execution and parity 480). Not self-approved.",
        "Amendments G1 and G2 of message 182 are closed by commit 219d1f9f."
       ]
      }
    - |-
      {
       "title": "P-305 decisions, revision 3 (adds to 184)",
       "decisions": [
        "Task split accepted: core-testing-project-auth 400, core-testing-loopback-router 480 production lines (estimates). Decisions of 184 stay; only R9 is replaced. The auth context owns the public-key endpoint and the posture-aware interceptor; the RouterHarness shield_url change belongs to the loopback task.",
        "Added check: agent calls on a Shield project need shield:check. The Router forwards the caller token to Shield Scan and fails closed (read from source, not run against a real Shield).",
        "Run on RouterHarness: a three-graph extension-shaped manifest, sanitized, registers with Shield enabled, disabled and absent and its graph selectors resolve.",
        "Contract vs Router: (1) a token without trace:write fails INTERNAL after the handler, not before it as the edge-case row says for unprivileged tokens; (2) the Router refuses a Shield bundle with a prompt_ref node lacking prompt_version, which ArtifactGenerator alone does not set; the harness accepts it as a named difference.",
        "Outside P-305: register_and_start rejects any manifest whose prompt_ref resolves, because the resolved text goes into graph config, which the manifest model forbids."
       ]
      }
    - |-
      {
       "title": "P-305 blueprint review 2: pass, with binding notes for the builders",
       "core-testing-project-auth": [
        "A1 Ed25519Backend is not an AuthBackend: it has no create_grpc_metadata, get_auth_metadata or project_id, so RouterClient raises AttributeError with it (observed). The context needs its own AuthBackend implementation that signs with it. No Core change is needed; a scratch adapter worked over real gRPC.",
        "A2 Overlap rule: with pytest-asyncio the fixture setup, the test body and the fixture teardown run in three different tasks (observed). A plain 'entering task differs from owner task' check would refuse a nested context in the test body under an async fixture. Refuse only when the owner task is still running; exit must work from another task. Test the fixture case.",
        "A3 The context must be able to sign both token families for one project and publish keys for more than one project; otherwise mixed-posture and re-registration rows cannot be written. Observed with one endpoint and per-project posture: all rows correct, including posture flipped off and on.",
        "A4 set_project_identity rejects empty tenants, so restoring an empty state goes through reset_project_identity, then the worker-binding and required-service setters. Set or clear those two on entry too, or values of an earlier bootstrap show through inside the context."
       ],
       "core-testing-loopback-router": [
        "B1 TENTH DIFFERENCE, must be closed by a check: ExecuteAgent and StreamAgent refuse input metadata whose graph_name differs from the resolved name project:<project>:<graph>. Observed through RouterClient.execute_agent(metadata={'graph_name': 'test_graph'}): PERMISSION_DENIED/SECURITY_ERROR, graph not run, default Router config. Source: runtime_evidence_setup.py _reject_authority_metadata_overrides. run_id, registration_hash, project_id, trace_id, tenant_id and agent_id in that metadata are ignored by the Router. Place the check after the tenant check and add a parity row. No current extension sends this key.",
        "B2 ELEVENTH DIFFERENCE, name it: manifest policy that depends on the Router deployment is not evaluated. Observed: observability.tracing transport exporter_profile registers, then every ExecuteTool call is PERMISSION_DENIED when the deployment lacks the profile. By source the same holds for agent calls, oss_direct and conductor verdict limits. Adjust the wording 'nine' in docstring and docs.",
        "B3 ExecuteTool: a caller pool override on a tool with a direct model, and a negative max_cost_micros, are FAILED_PRECONDITION on the Router (observed). Check the pool override next to the model pin; state both explicitly if they stay differences. Compare pins after dropping the ':SECRET_REF' suffix, as the Router does.",
        "B4 Response shape: parity compares only status and error-code. Also assert the envelope on both sides: ExecuteTool nests the result under output with tool_name, execution_ms, provenance; ExecuteAgent returns the state plus wall_ms; StreamAgent ends with event_type result. A harness returning the bare handler value would otherwise pass.",
        "B5 The Router error decorators pass a response factory; on a stream that yields an error unit before the final status. Use contextunit_error_response_factory from Core to match."
       ],
       "extension-inheritance-proof-and-docs": [
        "C1 ADR-0025 decision 4 names only HmacBackend for the auth context. Add Shield session signing when accepting it.",
        "C2 Document that a Shield project policy is not applied to minted tokens (part of 'no session token issuance')."
       ]
      }
    - '{"approved_max_net_loc": 500, "task": "core-testing-project-auth", "reason": "Blueprint estimate 400 was too low for two token families, the Shield key endpoint and exact restoration. Unneeded surface was removed first (544 to 502); the last duplicate block is being merged. Approved by the user on 2026-12-26."}'
    - '{"approved_max_net_loc": 540, "task": "core-testing-project-auth", "reason": "Review #193 requires fail-closed bundle resolution, server ownership before bind, one posture source and documented named differences. The file stays under the contract limit of 600 lines. Coordinator decision; the user calls such budget raises routine (2026-12-26)."}'
    - '{"approved_max_net_loc": 560, "task": "core-testing-project-auth", "reason": "Review #195/#196: one settings record per project, atomic registration, original errors kept through cleanup. File stays under 600 lines. Coordinator decision."}'
    - '{"title":"Contract revision 4: the harness takes no runtime decisions","source":"User decision of 2026-12-26: a harness simplifies test setup and must not hold logic parallel to production.","supersedes":"D2 posture per project, the posture-aware interceptor override, SessionSigner, register_project, strict services validation, and the boundary against Core production changes in #181 to #187, #195, #196","decisions":["ProjectAuthContext takes a manifest and calls the Core functions that register_and_start calls; the inline block of _register_and_start_impl moves into one Core function without a change in behavior","Signing comes from get_signing_backend; with Shield that is SessionTokenBackend against a loopback Shield, the only substitute","Posture is per process, as in the Router; mixed postures on one server are refused as the Router refuses them","Token revocation has no store: named difference","Router registration and execution rules needed by the loopback Router move to Core in the next task and services/router calls them"],"approved_max_net_loc":560}'
    - '{"approved_max_net_loc":650,"task":"core-testing-project-auth","reason":"The rules by which Shield authenticates a caller and grants a session token move from services/shield to Core, so that the loopback Shield holds no rule of its own. The found divergence: Shield keeps the parent identity and attenuates to the parent session, the loopback granted user_id and scope as asked. Coordinator decision."}'
    - '{"title":"core-testing-project-auth rearchitect: the two Shield RPCs become one Core flow over a store; the harness supplies data, never an answer","adr":["ADR-0025","ADR-0017","ADR-0002"],"answers_findings":[193,195,196,200],"supersedes":"Decision functions as the shared unit (#198/#199 wording ''rules are Core functions'') and the candidate''s session_issuance.py. #198 otherwise stands: manifest in, posture per process, one named revocation difference.","root_cause":"The shared unit was too small. Everything between the shared functions (reading the request, lookup order, building the answer, acquiring the session) was written again in the harness, and every review found another piece of it.","construction":{"C1 one flow":"A Core module in contextunity.core.security owns IssueSessionToken and GetProjectPublicKey from protobuf request plus call context to protobuf answer, including project-id parsing, caller authentication, revocation check, grant, signing and response envelope. Shield''s PKIHandler and the harness call the same two functions. The caller authentication step is also public there, because Shield''s RotateProjectKey needs it.","C2 store":"The flow reads through a narrow interface with four lookups by project id: HMAC secret, public key record (key, algorithm, kid), private key, policy; and a revocation interface with two async lookups (reason, project epoch). The names and shapes of ShieldDB and RevocationStore fit already except the HMAC secret, which is inline SQL today. The store returns records or None. It takes no payload and builds no error.","C3 move, do not rewrite":"The body is HEAD''s code of pki_session.py, pki_bootstrap.py and get_project_public_key moved in the same order. Do not split it again into verify/decide/render parts with value objects.","C4 async flow, sync loopback":"The flow stays async because the revocation store is. It needs only invocation_metadata() from the call context, so it accepts both the aio and the sync context. Core''s client calls Shield synchronously from the test''s loop thread, so the loopback is a sync grpc.server whose worker thread drives the coroutine per call. Only the two served methods are registered; gRPC itself answers UNIMPLEMENTED for the rest.","C5 session acquisition (new finding H5)":"Take the manifest-scoped session acquisition that bootstrap_loop and bootstrap_runtime_loop both write out today into one Core function in sdk/bootstrap. Both loops and the harness call it; the retry policy stays in the loops. The harness does not call get_signing_backend(shield_enabled=True).","C6 project install":"One Core function in sdk/bootstrap takes the validated manifest, installs identity, bindings and required services, and then checks the bundle. _register_and_start_impl and the harness call it."},"H5":{"severity":"blocking, missed by review 3","defect":"The candidate obtains the Shield session through get_signing_backend, which asks for no tenants, so the parent session holds only the project id. register_and_start asks for the manifest tenants. A token minted by the context for a project whose tenants differ from its id is refused.","evidence":"Probe on the candidate: allowed_tenants [t-a, t-b], auth.signing_backend.create_grpc_metadata(auth.mint_token()) raises SecurityError ''Requested tenant scope exceeds parent session''. test_shield_scoped_token_carries_minted_permissions_and_tenants hides it: it acquires its own parent session with the comment ''Mirror bootstrap_loop''."},"probe_of_construction":"HEAD''s own issue_session_token and get_project_public_key were run unchanged over an in-memory duck-typed store behind a sync grpc.server, next to the same code on ShieldDB: 12 of 12 id rows identical (padded, blank, non-string projectId, unknown, missing, camelCase) for both RPCs; Core''s synchronous client worked from a running event loop; renewal worked; an unserved RPC answered UNIMPLEMENTED.","rejected":{"a) decision functions with an RPC body per server":"This is the candidate. The harness keeps parsing, lookup order, envelope and error mapping. H1 and H2 are exactly there. Moving the parser and the key answer closes two cases and leaves the class open.","c) no loopback Shield":"Core has no seam for it. SessionTokenBackend requests a new token over gRPC for every scoped token and has no injectable issuer, and the interceptor fetches the key by URL. It would need a signer of its own (revision 3, rejected by the user), a patched client function, or a new issuer hook in production used by tests only.","aio loopback on its own loop thread":"Works in principle, but adds a loop thread and its shutdown. The sync server needs neither.","sharing ShieldService as a base class":"Would share the method objects, but changes shield_service.py outside the scope for no gain over calling one function.","split or descope":"Not needed. The Core flow without the harness would have one consumer, and the correction is smaller than the candidate."},"owners":{"Core security flow":"all rules and answers of the two RPCs, caller authentication, session signing format through Ed25519Backend","Core sdk/bootstrap":"project install, session acquisition","Core config":"detaching and putting back the cached config object","Shield":"custody and storage of keys, HMAC secrets, policy and revocation; RotateProjectKey, SyncProjectPolicy, interceptor, the error decorator on its servicer","Harness":"in-memory store values, server lifecycle, snapshot and restore, token minting through TokenBuilder. Nothing else"},"H3":"Valid, and it belongs in contextunity.core.config, next to override_env and in the same shape: a public function detaches the cached Core config and returns a callback that puts back the same object (or its absence) together with its dotenv sources. The config identity advances on both steps; it is never set back, because derived caches key on it. The harness must not touch the private variable. ServiceConfigRegistry.reset compares by object identity, so putting back an equal copy is not enough.","H4":"HEAD''s order is right: install, then the empty-bundle error. With graceful_fallback the process continues and a worker-only project keeps its bindings; a test task must not change that. HEAD also leaves required services untouched when the manifest has no services section; keep that too. The harness resets identity after its snapshot, so outer values do not show through, and restores the snapshot when the install raises. Errors therefore come on entry, not from the constructor.","candidate_parts":{"start_from":"the candidate worktree, not HEAD","back_to_HEAD_first":["services/shield handlers pki_session.py and pki_bootstrap.py, then move their bodies to Core","sdk/bootstrap/api.py"],"delete":["security/session_issuance.py","the loopback servicer class with its RPC bodies, unimplemented methods, key directory and temporary files","key_fetch_calls and issue_token_calls","the public projection attribute: its bundle lacks the toolkit step of register_and_start"],"keep":["ProjectAuthContext entry and exit, owner and LIFO guards, snapshot steps, original error kept through cleanup","mint_token, build_interceptor","the interceptor subclass with its revocation answer","most tests and the parity file"]},"named_differences":"One: the interceptor of the harness has no revocation store, so a revoked token is accepted there. In the loopback Shield the check itself runs, against an empty store. GetProjectPublicKey and IssueSessionToken are the only served RPCs; the others are UNIMPLEMENTED.","acceptance_rows":["R1 (H1, H2) One table runs both RPCs against Shield and the loopback for: padded, blank, unknown and missing id, projectId alone, non-string projectId with a valid project_id. Answers are equal including keys of the success payload, error, message and gRPC status.","R2 (#198/#199) The existing 20 grant and renewal rows stay, on the same two servers.","R3 (H5) For a manifest with tenants other than the project id, the backend the context installed carries a minted token through Core''s interceptor, without the test acquiring a session itself. Also for one tenant out of several.","R4 (H5) For one manifest, the tenants and required services that reach IssueSessionToken are the same from bootstrap_loop, bootstrap_runtime_loop and the context.","R5 (H3) A config object installed by a service registry is the same object after normal exit, setup error and body error; with nothing cached before, nothing is cached after.","R6 (H4) A worker-only manifest: register_and_start leaves the bindings and required services installed and raises the empty-bundle error; the context raises the same error and leaves the outer state. A manifest without a services section inside a populated outer context shows no outer required services.","R7 (#193, #196) TCP connect to the port is refused after normal exit, body error and a setup failure after bind; the original exception survives a failing cleanup.","R8 services/shield tests and tests/integration_inproc/shield tests that exist at HEAD pass without an edit. They guard the moved rules, because the parity table runs the same code on both sides.","R9 (class guard, checked by the reviewer) The testing package contains no reading of a request payload, no error answer and no token claims. A changed rule in the Core flow changes both servers at once."],"budget":{"recommended_max_net_loc":500,"auth_py_max_lines":360,"blueprint":400,"approved":650,"candidate":640,"why":"Estimate about 400: the moved flow is close to neutral (about +360 in Core, about -330 in Shield), bootstrap and config about +50, the harness about 320. The margin covers typed interfaces and docstrings. Above 500 means that something was rewritten instead of moved: stop and ask. The coordinator sets the value."},"builder_notes":["Ed25519Backend gets an in-memory private key as a third key source, so that the flow signs through it and neither side writes key files. The wire format is the one Shield writes today.","Keep pki_session.py and pki_bootstrap.py as the places where Shield binds its database to the Core interface: milestones P-001, S-002, S-003 and S-301 name these paths and the build gate lints doc links.","The harness kid keeps a random session suffix; the verifier cache is process-wide and keyed by URL and kid.","The default policy of the harness is provisioned data: the permissions that the grant flow requires for the manifest''s required services, from the same Core function, plus the manifest tenants. A caller may pass its own policy.","Core never imports services; the private key object is passed by the store and is not logged."],"next_task_loopback_router":"The same construction holds for the entry part, not for whole RPCs. RegisterManifest: request to verified, validated bundle is one flow and moves to Core with the Shield URL and config as arguments; storing and compiling stay in the Router. ExecuteTool, ExecuteAgent, StreamAgent: move one admission flow per RPC from request to admitted call or error over a registry lookup, and leave the runtime in the Router; the caller-supplied handler stands behind it. Two risks seen in the source: the execution helpers go through a facade that tests monkeypatch, and tool pins and overrides are resolved after admission. The 480-line estimate predates this; the coordinator should have it re-estimated before that build is claimed."}'
    - '{"approved_max_net_loc":500,"task":"core-testing-project-auth","supersedes":"650","reason":"Architect decision #202: the Shield flow is moved, not rewritten. Contract revision 5 carries the text of #202."}'
    deferred_findings:
    - 'Not introduced by core-testing-builders: packages/core/pyproject.toml declares package-data contextunity.core=py.typed and classifier Typing :: Typed, but no py.typed file exists under packages/core/src, so the built wheel carries none and extension type checkers do not see Core (including contextunity.core.testing) as typed. Suggested owner: coordinator to place the marker file in scope of extension-inheritance-proof-and-docs (its scope lacks packages/core/src) or record it in docs/plans/deferred-backlog.md.'
  metrics_summary:
    decisions_count: 11
    deferred_findings_count: 1
    failed_traces: 3
    passed_traces: 17
    task_receipts_count: 3
    tasks_cancelled: 2
    tasks_completed: 3
    tasks_total: 5
    total_claims: 27
    total_review_cycles: 4
    total_traces: 21
---

# Core Testing SDK (`contextunity.core.testing`) and Extension Inheritance Proof

## Outcome and Purpose

Extensions and platform suites import shared registration bundle builders, terminal trace
factories, and HMAC project-auth helpers from `contextunity.core.testing` instead of copying
private `tests/` helpers or installing platform service packages (`services/router`,
`services/brain`), per
[ADR-0025](../../../adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md).
Service harnesses (`RouterHarness`, `BrainHarness`) remain internal to the platform monorepo
under `tests/integration_inproc/`.

## Boundaries

- `contextunity.core.testing` is the sole published testing subpackage. It imports only
  `contextunity.core` and existing Core dependencies — zero new Core dependencies, zero optional
  extras, and zero upward imports (`ARCH-CORE-LEAF`).
- Helpers shorten test setup by calling existing Core functions as they are. They contain no
  runtime rules, no servers, no fake services, and require no changes in production code.
- `contextunity.core.testing` owns:
  - Transport-free builders: [`ManifestBundleBuilder`](../../../../packages/core/src/contextunity/core/testing/bundle.py),
    [`terminal_trace`](../../../../packages/core/src/contextunity/core/testing/traces.py), and
    [`terminal_trace_with_artifact_user`](../../../../packages/core/src/contextunity/core/testing/traces.py).
  - Project auth setup helpers: [`project_auth`](../../../../packages/core/src/contextunity/core/testing/auth.py)
    (context manager binding project identity and `HmacBackend` with exception-safe restoration)
    and [`mint_project_token`](../../../../packages/core/src/contextunity/core/testing/auth.py)
    (project-bound token minting through `TokenBuilder`).
- Service-internal harnesses (`RouterHarness` backed by `DispatcherService`, `BrainHarness` backed
  by `BrainService`) stay under `tests/integration_inproc/` and out of the published interface.
- `tests/integration_inproc/router/harness.py` re-exports `ManifestBundleBuilder` from
  `contextunity.core.testing`, and `BrainHarness` + trace tests import `terminal_trace` and
  `terminal_trace_with_artifact_user` from `contextunity.core.testing`.
- Changes in extension repositories are out of scope (tracked in `EC-005`, `BS-006`, `TR-003`).

## Edge cases

| Condition | Expected outcome |
| --- | --- |
| `contextunity.core.testing` imported with only `contextunity-core` installed | Import succeeds with zero service packages installed |
| Production module imports `contextunity.core.testing` | Lint fails on `INV-TEST-EXTENSION-SDK-BOUNDARY` |
| Caller mutates a built bundle from `ManifestBundleBuilder` | The builder and later builds are unaffected |
| Manifest with Shield enabled passes through `ManifestBundleBuilder` | `services.shield.enabled` is preserved unchanged in the built bundle |
| Test exits `project_auth` normally or via exception | Prior project identity and signing backend are restored (`BEFORE == AFTER`) |

---

## Tasks in this milestone

### task: core-testing-builders

```yaml
task_ref: core-testing-builders
target: Move ManifestBundleBuilder and the terminal trace factories into contextunity.core.testing and point RouterHarness, BrainHarness, and trace importers at it
scope:
- packages/core/src/contextunity/core/testing/
- packages/core/tests/
- tests/integration_inproc/
- docs/architecture/testing-standards.md
tags:
- default
invariants:
- INV-TEST-EXTENSION-SDK-BOUNDARY
- INV-TEST-CANONICAL-FIXTURES
acceptance_criteria:
- GIVEN an environment with only contextunity-core installed WHEN contextunity.core.testing is imported THEN ManifestBundleBuilder, terminal_trace, and terminal_trace_with_artifact_user are available without a new Core dependency.
- GIVEN the in-process suites WHEN they run against the moved builders THEN they pass, tests/integration_inproc/trace_terminal_harness.py is removed, and one definition of each builder exists in the repository.
contract_revision: 3
status: completed
receipt:
  run_id: P-305-20261225194529-3686065-1
  node_cursor: root:core-testing-builders.deliver
  gate_id: deliver
  worker_id: reviewer1-p305-builders
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 9300cbc1164f8cd49056e730ae7836268dcffef0
  committed_oid: 51abfde31af21469ab420d7b8f37d271be53eab9
  accepted_at: 2026-12-25T21:03:33.447Z
  need_proofs:
    core-testing-builders.build:
      check_results:
      - domain: code
        check: seam
        passed: true
        summary: 'code.seam reached packages/core/src/contextunity/core/testing/bundle.py::packages.core.src.contextunity.core.testing.bundle.ManifestBundleBuilder in 1 hop(s): packages/core/tests/test_testing_builders.py::packages.core.tests.test_testing_builders._INPUTS.anonymous@22:27 -> packages/core/src/contextunity/core/testing/bundle.py::packages.core.src.contextunity.core.testing.bundle.ManifestBundleBuilder'
        diagnostics: []
        execution_digest_salt: index_generation=6d4ef636981b9b2f9bc62c9552f63be8d4eb0e38617b2d466913ee3b38ab3aea;live_files_digest=5a478aad8470f673993a620a23be2c93882d965588b3992b99a89ba181c46111
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (41 warning(s), 100 rule(s) evaluated)
        diagnostics:
        - '[edit_pulse.new_file] packages/core/src/contextunity/core/testing/__init__.py:1 — new file absent at the baseline'
        - '[edit_pulse.new_file] packages/core/src/contextunity/core/testing/bundle.py:1 — new file absent at the baseline'
        - '[edit_pulse.new_file] packages/core/src/contextunity/core/testing/traces.py:1 — new file absent at the baseline'
        - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/testing/traces.py:75 — new public callable `terminal_trace`'
        - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/testing/traces.py:102 — new public callable `terminal_trace_with_artifact_user`'
        - '[xray.cochange] untouched sibling ''services/router/tests/models/test_base_classifier.py'' relates to ''tests/integration_inproc/router/harness.py'' (7 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/router/tests/models/test_classifier_budget.py'' relates to ''tests/integration_inproc/router/harness.py'' (6 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/router/tests/unit/models/test_budget.py'' relates to ''tests/integration_inproc/router/harness.py'' (6 shared commits/callees)'
        execution_digest_salt: index_generation=cde71ad3edf359e802f81d24460195eb381281b76dd56058c511da2732fd82cf;live_files_digest=74e55fc59701f55665249a1cc9dd1939ac00f50e8cee93ee7c4418a1eaf54d55
  rollup:
    verified_invariants:
      applicable:
      - INV-TEST-EXTENSION-SDK-BOUNDARY
      - INV-TEST-CANONICAL-FIXTURES
      verified: []
```

### task: core-testing-project-auth

```yaml
task_ref: core-testing-project-auth
target: Add project_auth and mint_project_token to contextunity.core.testing, adopt them in in-process tests, and prove Shield-enabled bundles pass through ManifestBundleBuilder unchanged
scope:
- packages/core/src/contextunity/core/testing/
- packages/core/tests/
- tests/integration_inproc/
depends_on:
- core-testing-builders
tags:
- default
invariants:
- INV-TEST-EXTENSION-SDK-BOUNDARY
- INV-TEST-CANONICAL-FIXTURES
acceptance_criteria:
- GIVEN project_auth WHEN a block exits normally or raises THEN the prior project identity and signing backend are restored cleanly.
- GIVEN mint_project_token WHEN called inside project_auth or with explicit overrides THEN it mints a project-bound ContextToken through TokenBuilder.
- GIVEN ManifestBundleBuilder with Shield enabled in services WHEN build() runs THEN the built bundle carries the Shield service entry unchanged.
- GIVEN tests/integration_inproc/worker/conftest.py, tests/integration_inproc/router_registration_push_support.py, and tests/integration_inproc/worker/test_trace_artifact_archive_inproc.py WHEN they use the helper THEN they are shorter and their suites pass.
- GIVEN packages/core/src/contextunity/core/testing/ WHEN ruff, basedpyright --warnings, and acdd lint --categories arch,syntax,docs --severity error run THEN all pass with zero services.* imports.
contract_revision: 6
status: completed
receipt:
  run_id: P-305-20261225194529-3686065-1
  node_cursor: root:core-testing-project-auth.deliver
  gate_id: deliver
  worker_id: reviewer4-p305-auth
  claim_revision: 1
  contract_revision: 1
  candidate_tree: b340b7f76df8f4a7302574def2a82cd74a66ada4
  committed_oid: 12311ee3cb966544847da825237ce3292a209b6f
  accepted_at: 2026-12-26T05:12:20.702Z
  need_proofs:
    core-testing-project-auth.build:
      check_results:
      - domain: code
        check: seam
        passed: true
        summary: 'code.seam reached packages/core/src/contextunity/core/testing/auth.py::packages.core.src.contextunity.core.testing.auth.project_auth in 1 hop(s): packages/core/tests/test_testing_auth.py::packages.core.tests.test_testing_auth.test_project_auth_restores_identity_and_backend.enter -> packages/core/src/contextunity/core/testing/auth.py::packages.core.src.contextunity.core.testing.auth.project_auth'
        diagnostics: []
        execution_digest_salt: index_generation=82224ac1af6133518809b88ab728674ecdceccb592780e1a2a98652d16232cf8;live_files_digest=9ecb545f2d4c70ec6cbea9b224de2c163b3444be96bdbbae5aafb95fca511e29
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (43 warning(s), 100 rule(s) evaluated)
        diagnostics:
        - '[edit_pulse.new_file] packages/core/src/contextunity/core/testing/auth.py:1 — new file absent at the baseline'
        - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/testing/auth.py:30 — new public callable `project_auth`'
        - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/testing/auth.py:59 — new public callable `mint_project_token`'
        - '[xray.cochange] untouched sibling ''tests/integration/router/registration_support.py'' relates to ''tests/integration_inproc/router_registration_push_support.py'' (5 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/conftest.py'' relates to ''tests/integration_inproc/router_registration_push_support.py'' (5 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/router/harness.py'' relates to ''tests/integration_inproc/router_registration_push_support.py'' (5 shared commits/callees)'
        execution_digest_salt: index_generation=6d82a7095635ea6d09ebbbf34295321573638fa66abf9c648c988897bef2bff5;live_files_digest=b67496522b4b0733ea7c0d7aa33c4bc2b314c95f2ea0927bd6223677a4078f0d
  rollup:
    verified_invariants:
      applicable:
      - INV-TEST-EXTENSION-SDK-BOUNDARY
      - INV-TEST-CANONICAL-FIXTURES
      verified: []
```

### task: extension-inheritance-proof-and-docs

```yaml
task_ref: extension-inheritance-proof-and-docs
target: Prove the built contextunity-core wheel from an extension's position without services/router or services/brain installed, verify INV-TEST-EXTENSION-SDK-BOUNDARY, document the published coordinates, and accept ADR-0025
scope:
- tests/contracts/
- docs/architecture/testing-standards.md
- docs/adr/
- TESTS.md
depends_on:
- core-testing-project-auth
tags:
- default
invariants:
- INV-TEST-EXTENSION-SDK-BOUNDARY
acceptance_criteria:
- GIVEN a wheel built from packages/core and installed outside the monorepo source tree with neither contextunity-router nor contextunity-brain installed WHEN a sample extension test imports ManifestBundleBuilder, terminal_trace, project_auth, and mint_project_token from contextunity.core.testing THEN it passes without importing any tests.* or services.* module.
- GIVEN a production module that imports contextunity.core.testing WHEN acdd lint --categories arch --severity error runs THEN it fails on INV-TEST-EXTENSION-SDK-BOUNDARY; without that import it passes.
- GIVEN the updated documents WHEN acdd docs check runs THEN every link resolves and ADR-0025 is accepted in its file and in docs/adr/index.md.
contract_revision: 4
status: completed
receipt:
  run_id: P-305-20261225194529-3686065-1
  node_cursor: root:extension-inheritance-proof-and-docs.deliver
  gate_id: deliver
  worker_id: reviewer1-p305-docs
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 4911dcce852eed803ace2e7a543c5bf536684516
  committed_oid: b78fff1a8be438627d65df9f8c21def233981729
  accepted_at: 2026-12-26T05:34:23.396Z
  need_proofs:
    extension-inheritance-proof-and-docs.build:
      check_results:
      - domain: code
        check: seam
        passed: true
        summary: 'code.seam: pure test/type/const scope covered by matching test target'
        diagnostics: []
        execution_digest_salt: index_generation=0813f11606f6ef37e1170f0d7b9e81efb611b31810407bc438bb67d63328b6c4;live_files_digest=f5f2f8828504833f916039c9bb8d55795eb31df8d935307d8c9c58becad1154c
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (29 warning(s), 100 rule(s) evaluated)
        diagnostics:
        - '[xray.cochange] untouched sibling ''docs/milestones/P-306-inproc-legacy-test-migration-and-ratchet-burn-down.md'' relates to ''docs/adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md'' (3 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/contracts/test_architecture_testing_boundaries.py'' relates to ''TESTS.md'' (3 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''docs/adr/0019-router-model-hierarchy-providers-and-capability-dispatch.md'' relates to ''docs/adr/index.md'' (2 shared commits/callees)'
        execution_digest_salt: index_generation=c19937562341cf85c6bbdd40993ed2b0de6e1b90fa508f07dae11d7e8a9d8d50;live_files_digest=da58fd5e13efb3b094dbd0aff4370b45d3219c728f8f69aa262b4c9c4302a5b2
  rollup:
    verified_invariants:
      applicable:
      - INV-TEST-EXTENSION-SDK-BOUNDARY
      verified: []
```
