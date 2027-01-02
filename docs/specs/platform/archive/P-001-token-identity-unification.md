---
id: P-001
title: Platform token identity unification
spec: contract
doc_type: contract
status: completed
services:
- core
- shield
- router
- brain
release: '0.6'
depends_on: []
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/tokens.py
- packages/core/src/contextunity/core/token_utils/
- packages/core/src/contextunity/core/engram_service_binding.py
- packages/core/src/contextunity/core/security/backend_resolver.py
- packages/core/src/contextunity/core/auth_posture.py
- packages/core/src/contextunity/core/authz/
- packages/core/src/contextunity/core/sdk/identity.py
- packages/core/tests/test_tokens.py
- packages/core/tests/test_security.py
- packages/core/tests/test_auth_posture.py
- packages/core/tests/test_engram_service_binding.py
- services/shield/src/contextunity/shield/service/handlers/pki_session.py
- services/shield/src/contextunity/shield/service/handlers/pki_policy.py
- services/shield/tests/test_pki.py
- tests/integration_inproc/shield/test_pki_handler_inproc.py
- tests/integration_inproc/test_router_registration_push.py
- services/router/src/contextunity/router/service/registration_auth.py
- services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_identity.py
- services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_setup.py
- services/router/src/contextunity/router/service/mixins/execution/trace_persistence.py
- services/router/src/contextunity/router/modules/observability/evidence_validation.py
- services/router/src/contextunity/router/modules/observability/run_evidence.py
- services/router/tests/unit/test_runtime_evidence_identity.py
- services/brain/src/contextunity/brain/service/handlers/engrams.py
- services/brain/src/contextunity/brain/service/handlers/cell_write.py
- services/brain/tests/test_engram_service_binding.py
- services/worker/tests/test_brain_token.py
- tests/integration_inproc/brain/knowledge_handlers_support.py
- tests/integration_inproc/brain/test_knowledge_handlers_inproc.py
- tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py
- docs/architecture/security-model.md
- docs/architecture/debug_observability_baseline.md
invariants:
- 'INV-TOKEN-UUID: Newly issued platform token_id values use canonical UUIDv4 strings across root, delegated, session, and service tokens.'
- 'INV-TOKEN-AUTHORITY: Token kind, project binding, permissions, issuance time, and revocation authority come from verified signed claims rather than token_id formatting.'
- 'INV-TOKEN-ATTENUATION: Attenuation preserves token identity and narrows authority; a new issuance receives a new token identity.'
- 'INV-TOKEN-CRYPTOGRAPHY: UUID identifies a token; existing signatures, signing keys, expiry, and authorization checks authenticate it.'
acceptance_criteria:
- 'AC-1: GIVEN root, session, and service token issuers WHEN a new platform token is minted THEN token_id is a canonical lowercase hyphenated UUIDv4 and token kind is carried in a verified signed claim.'
- 'AC-2: GIVEN two Shield session issuances for the same project in the same clock second WHEN issued, renewed, rotated, or revoked THEN both have distinct UUIDs and fail-closed checks (parent/per-token/project-epoch revocation, expiry, project binding, signed-kind tampering) hold without relying on a session: prefix.'
- 'AC-3: GIVEN a cached service token WHEN reused THEN the stable service identity hits the cache while replacement issuance mints a new UUID; Engram UUID binding and verified principal propagation succeed across Core, Brain, and Router.'
- 'AC-4 (DEF-002): GIVEN UUID issuance and the bounded legacy-token compatibility policy WHEN a verified userless token reaches validate_canonical_identifier THEN DEF-002 no longer reproduces without loosening the principal validation grammar, and protected capture without user_id remains denied before execution.'
required_skills:
- acdd
- contract-planning
- test-suite-rules
- code-quality
closure:
  status: completed
  closed_at: 2026-12-31T22:12:30.150Z
  target_base: main
  target_base_commit: 1841b19b712c10a88ba42bce925bdcc6e9d03112
  task_receipts:
    canonical-token-identity-contract:
      run_id: P-001-20261231161452-1397201-1
      node_cursor: root:canonical-token-identity-contract.deliver
      gate_id: deliver
      worker_id: deliver-p001-t1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 4a91c255ef5de8a92cbf9823886ee8854af93eae
      committed_oid: ff2a99742983298d33b509ac404a96b60318ac3e
      accepted_at: 2026-12-31T17:15:11.898Z
      need_proofs:
        canonical-token-identity-contract.quick_fix:
          check_results:
          - domain: code
            check: diff_bounds
            passed: true
            summary: 'code.diff_bounds passed: 11/200 changed lines against ''build'''
            diagnostics: []
            execution_digest_salt: against=build;base=ff7914dda2bdce0c4e01df66422e4bd3080025d3;candidate=4a91c255ef5de8a92cbf9823886ee8854af93eae;max=200;allow_new=false
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (29 warning(s), 139 rule(s) evaluated)
            diagnostics:
            - '[edit_pulse.new_file] packages/core/src/contextunity/core/token_utils/identity.py:1 — new file absent at the baseline'
            - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/token_utils/identity.py:31 — new public callable `new_token_id`'
            - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/token_utils/identity.py:36 — new public callable `is_canonical_token_id`'
            - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/token_utils/identity.py:41 — new public callable `validate_canonical_token_id`'
            - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/token_utils/identity.py:48 — new public callable `is_admitted_legacy_token_id`'
            - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/token_utils/identity.py:56 — new public callable `validate_wire_token_id`'
            - '[xray.reuse_hint] packages/core/src/contextunity/core/token_utils/contracts.py:109: reuse_hint (67% similar): ''header_value'' resembles ''_normalize_auth_header'' at packages/core/src/contextunity/core/grpc_metadata.py:24 (1 inbound callers) — `def _normalize_auth_header(value: str | bytes | object) -> str:`'
            - '[xray.cochange] untouched sibling ''packages/core/tests/test_auth_posture.py'' relates to ''packages/core/tests/test_tokens.py'' (8 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''packages/core/tests/test_permissions.py'' relates to ''packages/core/tests/test_tokens.py'' (7 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/shield/test_pki_handler_inproc.py'' relates to ''packages/core/tests/test_tokens.py'' (7 shared commits/callees)'
            execution_digest_salt: index_generation=01255b2c66f9b6d0b01b73b3b44c8f0643a2ab0fb2514a09c4caa6c798327edc;live_files_digest=017aa202fe7420cfbd216f6b4ce139742b0a048ffaae664a85786cfba9a2c36e
      rollup:
        verified_invariants:
          applicable:
          - INV-TOKEN-UUID
          - INV-TOKEN-AUTHORITY
          - INV-TOKEN-CRYPTOGRAPHY
          verified: []
    principal-token-identity-alignment:
      run_id: P-001-20261231161452-1397201-1
      node_cursor: root:principal-token-identity-alignment.deliver
      gate_id: deliver
      worker_id: deliver-p001-t4
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 22181f779275bebf5c83742cefb0013918efcd4c
      committed_oid: bb3ef7733e021abfe846852f9726a058a049ee20
      accepted_at: 2026-12-31T19:46:56.017Z
      rollup:
        verified_invariants:
          applicable:
          - INV-TOKEN-UUID
          verified: []
    service-and-runtime-token-identity:
      run_id: P-001-20261231161452-1397201-1
      node_cursor: root:service-and-runtime-token-identity.deliver
      gate_id: deliver
      worker_id: deliver-p001-t3
      claim_revision: 1
      contract_revision: 2
      candidate_tree: 9d13493be3e4c0e5f72dba59a377c2ab6e8ed9fa
      committed_oid: da899b73c9fe4e1b8abee58d0083e8180f43e9bf
      accepted_at: 2026-12-31T19:08:31.426Z
      need_proofs:
        service-and-runtime-token-identity.quick_fix:
          check_results:
          - domain: code
            check: diff_bounds
            passed: true
            summary: 'code.diff_bounds passed: 168/200 changed lines against ''build'''
            diagnostics: []
            execution_digest_salt: against=build;base=8b1c1e5c30b516bf42ef7ed90fb0cfee06a19822;candidate=9d13493be3e4c0e5f72dba59a377c2ab6e8ed9fa;max=200;allow_new=false
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (58 warning(s), 139 rule(s) evaluated)
            diagnostics:
            - |-
              [xray.reuse_hint] services/brain/src/contextunity/brain/service/handlers/engrams.py:125: reuse_hint (49% similar): 'SetTenantEngramAuthority' resembles 'CreateCellEdges' at services/brain/src/contextunity/brain/service/handlers/cell_edges.py:91 (0 inbound callers) — `async def CreateCellEdges(
                      self,
                      request: contextunit_pb2.ContextUnit,
                      context: grpc.ServicerContext,
                  ) -> contextunit_pb2.ContextUnit:`
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/test_execute_tool_trace_evidence_inproc.py'' relates to ''tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py'' (23 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/test_graph_first_terminal_contract.py'' relates to ''tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py'' (15 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/brain/src/contextunity/brain/service/handlers/memory.py'' relates to ''services/brain/src/contextunity/brain/service/handlers/cell_write.py'' (12 shared commits/callees)'
            execution_digest_salt: index_generation=dc33ee8b022fa68ff6d26aeeb4928b54e6033cbe36c69c3c88f4946c4a22cdf1;live_files_digest=d619508139fe4a66c260177505b8ffbc622dc8a9f79add8cbd36aff8f2f648e6
      rollup:
        verified_invariants:
          applicable:
          - INV-TOKEN-UUID
          - INV-TOKEN-AUTHORITY
          verified: []
    shield-uuid-session-authority:
      run_id: P-001-20261231161452-1397201-1
      node_cursor: root:shield-uuid-session-authority.deliver
      gate_id: deliver
      worker_id: deliver-p001-t2
      claim_revision: 1
      contract_revision: 1
      candidate_tree: ed0836f02257ec32594db68a57a9a5ecdf5821fa
      committed_oid: eb4fa8b7512f1d988a77e55b2ebd208bc6d22e63
      accepted_at: 2026-12-31T18:16:38.384Z
      need_proofs:
        shield-uuid-session-authority.quick_fix:
          check_results:
          - domain: code
            check: diff_bounds
            passed: true
            summary: 'code.diff_bounds passed: 74/200 changed lines against ''build'''
            diagnostics: []
            execution_digest_salt: against=build;base=1fee599059bc5dcda0f61fade33c272b86014242;candidate=ed0836f02257ec32594db68a57a9a5ecdf5821fa;max=200;allow_new=false
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (8 warning(s), 139 rule(s) evaluated)
            diagnostics:
            - '[xray.cochange] untouched sibling ''packages/core/src/contextunity/core/security/interceptors.py'' relates to ''packages/core/tests/test_security.py'' (12 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/shield/test_session_renewal_security_inproc.py'' relates to ''tests/integration_inproc/shield/test_pki_handler_inproc.py'' (9 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''packages/core/tests/test_tokens.py'' relates to ''packages/core/tests/test_auth_posture.py'' (8 shared commits/callees)'
            execution_digest_salt: index_generation=1f3c4a11da6a930057d8a1d9c8725e04e09221f7d0c145982f1bf57bc6a935cf;live_files_digest=8e024206af5f1500fe1c3acbb39779d11de62ba9fffd22a93e508f333517bd0d
      rollup:
        verified_invariants:
          applicable:
          - INV-TOKEN-UUID
          - INV-TOKEN-AUTHORITY
          - INV-TOKEN-ATTENUATION
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-TOKEN-UUID
      - INV-TOKEN-AUTHORITY
      - INV-TOKEN-CRYPTOGRAPHY
      - INV-TOKEN-ATTENUATION
      verified: []
    decisions:
    - |-
      P-001 Architectural Decisions (Platform Token Identity Unification)

      1. Canonical Token Identity & Closed Signed TokenKind (Core SSOT):
         - Owner: packages/core/src/contextunity/core/tokens.py + packages/core/src/contextunity/core/token_utils/{contracts,serialization}.py + packages/core/src/contextunity/core/engram_service_binding.py.
         - Canonical format: lowercase hyphenated RFC 4122 UUIDv4 (8-4-4-4-12 lowercase hex, version=4, RFC 4122 variant) minted by one canonical Core helper across root (TokenBuilder.mint_root), Shield session (PKIHandler.issue_session_token), and service (mint_service_token / get_brain_service_token) issuers.
         - Signed kind claim: closed StrEnum TokenKind (root, session, service) carried as an explicit signed field on ContextToken and serialized/parsed through token_utils/contracts.py and token_utils/serialization.py. Attenuation (TokenBuilder.attenuate) preserves parent token_id and token_kind verbatim and cannot widen authority.
         - Construction & wire invariants: ContextToken enforces canonical lowercase UUIDv4 whenever token_kind is present; unknown/malformed token_kind or non-UUIDv4 token_id paired with a non-None token_kind fails closed at deserialization/verification.
         - Single wire payload encoder: token_utils/serialization.py exposes the canonical payload dict builder consumed by both serialize_token and Shield pki_session.py so Shield session issuance cannot drift from Core's wire schema.
         - EngramServiceBinding tightens its UUID check to canonical lowercase UUIDv4 and rejects non-service token_kind (ROOT/SESSION), retaining compatibility with None for out-of-scope existing Engram caller (router/cortex/consolidation/service.py) until its own migration.

      2. Bounded Legacy-Token Compatibility Policy (Modeled on ADR-0017 LEGACY_PROJECT_BINDING_MIGRATION_ENABLED):
         - Code-owned, non-operator-configurable constant LEGACY_TOKEN_ID_COMPAT_ENABLED (default True for the bounded migration window; retired in a dedicated follow-up after active signed legacy tokens expire and SDK bootstrap/stream local-HMAC constructors migrate).
         - Applies strictly to legacy signed payloads lacking token_kind (token_kind is None). Admitted legacy token_id class is bounded to non-empty <=128-char ASCII starting with [A-Za-z0-9] ([A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}), covering tok-<urlsafe>, session:<project>:<ts>, and named service tokens (e.g. router-brain-service, <project>-service, <project>-executor).
         - Verified legacy IDs are preserved verbatim and NEVER rewritten into synthetic principals.
         - Legacy bare URL-safe tokens beginning with '_' or '-' (DEF-002 class) fall outside the admitted compatibility class and fail closed at Core verification (forcing reissuance as UUIDv4) before reaching validate_canonical_identifier.
         - When LEGACY_TOKEN_ID_COMPAT_ENABLED is False, verification rejects all non-UUIDv4 token_ids and disables legacy session: prefix fallback in revocation/renewal/rotation.

      3. Signed-Claim Session Authority & Revocation (Replacing 3 session: Prefix Parsers):
         - Owners: services/shield/src/contextunity/shield/service/handlers/{pki_session,pki_policy}.py and packages/core/src/contextunity/core/security/backend_resolver.py.
         - backend_resolver.is_token_revoked resolves project-epoch revocation from signed token_kind == SESSION + ProjectBound.project_id + finite iat (failing closed if ProjectBound or finite iat is missing on a signed SESSION token). Legacy session:<project>:<ts> parsing executes ONLY when token_kind is None and LEGACY_TOKEN_ID_COMPAT_ENABLED is True (and fails closed if ProjectBound conflicts with legacy prefix project).
         - pki_session.issue_session_token and pki_policy.rotate_project_key classify parent session tokens via signed token_kind == SESSION (plus bounded legacy session: fallback when token_kind is None), cross-checked against the verified bearer kid: Ed25519 session credentials lacking SESSION kind (tampered to root/service or stripped) and HMAC bootstrap credentials claiming SESSION kind both fail closed as unauthenticated.
         - revocation_id (session:<project>:<random>) retains its distinct role and cross-project revoke_token confinement check in pki_policy.py.
         - On-sight complexity burndown inside touched seams: decompose issue_session_token (cc 75 -> <=20) and is_token_revoked (cc 31 -> <=20) along domain seams; keep tokens.py strictly below 600 prod lines.

      4. Service Token Cache Separation & Runtime Principal Alignment (DEF-002):
         - mint_service_token / get_brain_service_token keep stable service identity as cache key and provenance ("service:<identity>") while minting a distinct canonical UUIDv4 token_id + token_kind=SERVICE + finite iat on each fresh or post-expiry replacement issuance. Cache hit returns the identical cached token; replacement issuance receives a new UUIDv4.
         - VerifiedAuthContext.from_token preserves strict EngramServiceBinding gating for caller_kind="service". sdk/identity.py docstring updated away from named token_id pattern.
         - Router runtime_evidence_identity.py preserves verified user_id or token_id verbatim (no synthetic rewrite); evidence_validation.validate_canonical_identifier grammar remains strictly unchanged. Ordinary userless service traces keep effective_user_id=None; protected model-I/O capture without user_id stays denied before execution in both required and best_effort modes (service-principal artifacts deferred to P-002).
         - Empirical test-location note: test_execute_tool_rpc_persists_redacted_trace_and_requires_trace_write[service-best-effort-capture-denied] lives in tests/integration_inproc/test_execute_tool_trace_evidence_inproc.py (run as verification proof alongside extended tests in test_runtime_evidence_trace_roundtrip.py and test_runtime_evidence_identity.py).

      5. Audit Spec Triage (AUD-001 & AUD-002):
         - AUD-001 DEF-002: owned and closed by P-001 (AC-4, principal-token-identity-alignment). Zero active AUD-001/AUD-002 finding blocks carry owner_spec == P-001.
         - Unassigned planned AUD-002 findings intersecting P-001 owners kept in backlog (out of P-001 contract scope): U2-005 (ed25519 signing-domain/interceptors, composes with P-003 K8), U2-019 (config secret min-length), U2-021 (bootstrap claim provenance in pki_session/brain), U2-023 (hmac.py kid logging, P-003 scope).
         - Active AUD-002 findings owned by other specs left untouched: U2-053 (P-003, backend_resolver Redis pooling/CancelledError), U2-112 (P-304, authz/access_manager dead tail).
         - Deferred follow-up noted for pre-cutover retirement of LEGACY_TOKEN_ID_COMPAT_ENABLED: migrate SDK bootstrap/stream local-HMAC constructors (sdk/bootstrap/{client,loop}.py, sdk/streaming/bidi.py) and router/cortex/consolidation/service.py to explicit UUIDv4 + TokenKind.SERVICE before flipping LEGACY_TOKEN_ID_COMPAT_ENABLED=False.
    - |-
      P-001 Architectural Decisions (Rev 2 — Addressing Blueprint Review Findings #246)

      All 4 findings from blueprint_synthesis.review (#246) are resolved cleanly while preserving all accepted rev-1 invariants, ADR-0017 posture guarantees, AUD-001/AUD-002 triage, and DEF-002 closure:

      1. [Finding #4 — tokens.py 600-LOC Ceiling & Cycle-Free Leaf Module]:
         - Place all leaf token identity primitives in a new stdlib-only module inside already-admitted scope: packages/core/src/contextunity/core/token_utils/identity.py (TokenKind StrEnum, LEGACY_TOKEN_ID_COMPAT_ENABLED, new_token_id, is_canonical_token_id, validate_canonical_token_id, is_admitted_legacy_token_id, validate_wire_token_id, parse_legacy_session_project_id, is_session_token).
         - Convert packages/core/src/contextunity/core/token_utils/__init__.py to PEP 562 lazy __getattr__ (with TYPE_CHECKING imports and unchanged __all__) so tokens.py cleanly imports and re-exports identity symbols at top level with zero runtime circular import and zero static import cycle.
         - tokens.py remains well below the 600 prod-line ceiling (~565-575 lines across Tasks 1 and 3).

      2. [Finding #3 — Single-Owner VerifierAuthority <-> TokenKind Enforcement in auth_posture.py]:
         - Admit packages/core/src/contextunity/core/auth_posture.py and packages/core/tests/test_auth_posture.py into P-001 owners and Task 2 (shield-uuid-session-authority) scope (confirmed zero overlap with wave0-p309 and wave0-r103).
         - Enforce the closed VerifierAuthority <-> TokenKind invariant once inside auth_posture.resolve_verified_project_binding (covering all 5 verification surfaces: ServicePermissionInterceptor, Router registration_auth, Shield pki_bootstrap, Core token_utils/http, and CLI auth):
           * VerifierAuthority.SHIELD_PROJECT requires token.token_kind is TokenKind.SESSION, OR (strictly when token.token_kind is None and LEGACY_TOKEN_ID_COMPAT_ENABLED is True) parse_legacy_session_project_id(token.token_id) == verifier_project; any tampered token_kind ('root'/'service'), UUIDv4 token with missing token_kind, or mismatched legacy project raises PermissionError fail-closed.
           * VerifierAuthority.PLATFORM_HMAC rejects token.token_kind is TokenKind.SESSION (raises PermissionError fail-closed), while continuing to admit token_kind in (TokenKind.ROOT, TokenKind.SERVICE, None) during the bounded legacy window.
         - Remove duplicated bearer extraction / kid re-parsing from services/shield/src/contextunity/shield/service/handlers/{pki_session,pki_policy}.py: after pki_bootstrap.verify_project_bootstrap_token succeeds, both handlers classify parent sessions strictly via the shared Core predicate is_session_token(verified_token.token_id, verified_token.token_kind).
         - backend_resolver.py deletes its local _SESSION_TOKEN_ID_RE/_parse_session_project_id and consumes token_utils.identity directly; Task 2 test_security.py verifies TokenKind.SESSION epoch checks via real Ed25519Backend + VerifierAuthority.SHIELD_PROJECT plus negative PLATFORM_HMAC+SESSION tampering rejection.

      3. [Finding #1 — Missed Production Consumer Brain cell_write.py + Knowledge Handler Test Harness]:
         - Admit services/brain/src/contextunity/brain/service/handlers/cell_write.py, tests/integration_inproc/brain/knowledge_handlers_support.py, and tests/integration_inproc/brain/test_knowledge_handlers_inproc.py into P-001 owners and Task 3 (service-and-runtime-token-identity) scope (confirmed zero overlap with wave0-p309 and wave0-r103).
         - Update cell_write._resolved_source_producer to derive verified service producer provenance ('router-brain-service' -> 'auto_extract', 'worker-brain-service' -> 'synthesis', '<name>-brain-service' -> '<name>') from signed TokenKind.SERVICE + verified provenance root ('service:<identity>'), with bounded legacy token.token_id fallback strictly when token_kind is None and LEGACY_TOKEN_ID_COMPAT_ENABLED is True; non-service ROOT/SESSION tokens never gain service producer identity even if provenance carries a matching string.
         - Update knowledge_handlers_support.knowledge_token (which previously called replace(mint_root_token, token_id=service_token_id), violating ContextToken's TokenKind+UUIDv4 invariant once Task 1 lands) to mint a valid UUIDv4 TokenKind.SERVICE token with provenance=('service:<service_token_id>',), and extend test_knowledge_handlers_inproc.py to cover UUIDv4 service producers, spoofed ROOT provenance denial, and legacy compat boundary.

      4. [Finding #2 — Missed Test Consumer services/worker/tests/test_brain_token.py]:
         - Admit services/worker/tests/test_brain_token.py into P-001 owners and Task 3 scope (confirmed zero overlap with wave0-p309 and wave0-r103).
         - Update test_manifest_project_identity_reaches_brain_metadata (line 220) from token.token_id == 'worker-brain-service' to assert is_canonical_token_id(token.token_id), token.token_kind is TokenKind.SERVICE, and token.provenance == ('service:worker-brain-service',).

      5. [Honest Budgets & Scope Amendment Note]:
         - Task 1 (canonical-token-identity-contract): max_net_loc=380 (unchanged).
         - Task 2 (shield-uuid-session-authority): max_net_loc=420 (adjusted from 360 to account honestly for auth_posture.py + test_auth_posture.py).
         - Task 3 (service-and-runtime-token-identity): max_net_loc=460 (adjusted from 420 to account honestly for cell_write.py + knowledge_handlers_support.py + test_knowledge_handlers_inproc.py + worker/tests/test_brain_token.py).
         - Task 4 (principal-token-identity-alignment): max_net_loc=220 (unchanged).
         - Note for coordinator/builders: extend P-001 task scopes via acdd extend-scope (or spec owner amendment) for the 6 newly admitted files before claiming Tasks 2 and 3: packages/core/src/contextunity/core/auth_posture.py, packages/core/tests/test_auth_posture.py, services/brain/src/contextunity/brain/service/handlers/cell_write.py, tests/integration_inproc/brain/knowledge_handlers_support.py, tests/integration_inproc/brain/test_knowledge_handlers_inproc.py, services/worker/tests/test_brain_token.py.
    - 'Routed #289 item 5 / #292 to Task 3 (service-and-runtime-token-identity): admitted services/router/src/contextunity/router/service/registration_auth.py and tests/integration_inproc/test_router_registration_push.py into P-001 owners & Task 3 scope so registration_auth.py:149 classifies session authority on the key-version part of kid (matching line 55) rather than matching ''session'' anywhere in project name, with regression test coverage and full arch_review + impl_review.'
  metrics_summary:
    decisions_count: 3
    deferred_findings_count: 0
    failed_traces: 5
    passed_traces: 23
    schema_version: 1
    task_receipts_count: 4
    tasks_cancelled: 0
    tasks_completed: 4
    tasks_total: 4
    total_claims: 40
    total_review_cycles: 5
    total_traces: 31
---

# Platform token identity unification

## Outcome

Unify `token_id` across the platform on canonical lowercase, hyphenated UUIDv4
strings. Core owns the shared contract; Shield and service issuers consume it;
Router and other consumers accept the same identity contract. This is a separate
platform milestone, discovered during R-102 verification. It does not change
R-102 model execution contracts or claim that the token defect is fixed.

## Note: current problem and motivation

The current issuers use several incompatible conventions:

| Issuer or consumer | Current identity convention | Source |
| --- | --- | --- |
| Core root token | `secrets.token_urlsafe(32)` | [tokens.py](../../../../packages/core/src/contextunity/core/tokens.py), `TokenBuilder.mint_root` |
| Shield delegation root | Caller-provided ID or `secrets.token_urlsafe(16)`; no request-path caller, deleted by [S-003](../../shield/archive/S-003-shield-service-hardening.md) | `services/shield/src/contextunity/shield/delegation.py` |
| Shield session | `session:<project_id>:<integer timestamp>` | [pki_session.py](../../../../services/shield/src/contextunity/shield/service/handlers/pki_session.py) |
| Core service token | Caller-provided stable name, also used by the service-token cache | [tokens.py](../../../../packages/core/src/contextunity/core/tokens.py), `mint_service_token` |
| Engram service binding | Requires a UUID token ID | [engram_service_binding.py](../../../../packages/core/src/contextunity/core/engram_service_binding.py), `EngramServiceBinding.validate_token_claims` |

### Observed failure in R-102

A URL-safe generated token ID can begin with `_` or `-`. Router selects the
verified `token_id` as the service principal when `user_id` is absent, then
constructs `ExecutionIdentity`. Its `principal_id` passes through
`validate_canonical_identifier`, whose grammar requires an initial ASCII letter
or digit. Consequently, a legitimately issued and verified token can fail
runtime evidence construction because of its random first character.

Sources: [runtime_evidence_identity.py](../../../../services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_identity.py)
and [evidence_validation.py](../../../../services/router/src/contextunity/router/modules/observability/evidence_validation.py).
The observed integration failure is
`test_execute_tool_rpc_persists_redacted_trace_and_requires_trace_write[service-best-effort-capture-denied]`
in [test_runtime_evidence_trace_roundtrip.py](../../../../tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py):
the intended protected-capture denial is preceded by an identifier validation
failure. This is an issuer/consumer contract mismatch, not invalid credentials.

UUID unification provides a single inspectable and validated identity format,
removes the random leading-character mismatch, and aligns existing UUID-only
service bindings with other token families. Independent session issuances also
receive distinct IDs when issued for the same project within one second.
Project, token kind, and time become explicit signed claims rather than encoded
segments of an identifier.

A UUID is an identifier, not a replacement for a bearer token, HMAC secret,
Ed25519 key, API key, or signature. The motivation is contract consistency and
issuance identity, not increased credential entropy.

## Authority and required boundaries

Apply [ADR-0017](../../../adr/0017-auth-runtime-postures-and-signed-project-binding.md)
and the [security model](../../../architecture/security-model.md). Preserve the
existing authentication postures, signed project binding, tenant isolation,
permissions, expiry, and fail-closed verification.

> [!IMPORTANT]
> Invariant: Every new token issuance has a canonical UUIDv4 `token_id`.
> Attenuation retains its parent's token identity and cannot widen authority.

> [!IMPORTANT]
> Invariant: Session recognition and project-epoch revocation use verified
> signed claims. Removing a `session:` prefix cannot disable a revocation,
> renewal, parent-validity, or key-rotation check.

The current session prefix is consumed by
[backend_resolver.py](../../../../packages/core/src/contextunity/core/security/backend_resolver.py),
[pki_session.py](../../../../services/shield/src/contextunity/shield/service/handlers/pki_session.py),
and [pki_policy.py](../../../../services/shield/src/contextunity/shield/service/handlers/pki_policy.py).
Replace their format-derived authority together with issuance. Freeze the
shared signed token-kind contract before production edits; do not infer project
or token kind from a UUID or an unverified key identifier.

Keep stable service identity separate from a token issuance ID. Preserve service
token reuse while cached, and give a newly minted replacement its own UUID.
Preserve revocation identifiers and their security semantics; `revocation_id`
has a distinct role from `token_id`.

Existing signed tokens retain their original signed bytes. The implementation
contract must specify a bounded expiry/reissuance and compatibility policy for
existing URL-safe, named, and structured session IDs before enabling strict UUID
validation. Changing only the generator does not repair existing tokens. Do not
silently rewrite a verified token ID into a synthetic principal.

Ordinary service traces retain `effective_user_id = token.user_id`, including
`None`. Both required and best-effort protected capture without `user_id` remain
rejected before execution. Service-principal artifact support requires separate
authority and is outside this milestone.

## Quantified Baseline and Target

- Incompatible token identity formats across active issuers (`tokens.py`, `pki_session.py`, `engram_service_binding.py`): **`4` incompatible formats -> `1` canonical lowercase UUIDv4 contract**.
- Format-derived session authority readers (`backend_resolver.py`, `pki_session.py`, `pki_policy.py`): **`3` prefix-parsing callers -> `0` prefix-parsing callers** (all switched to verified signed claims).
- `DEF-002` leading `_`/`-` identifier rejection on userless service tokens: **`1` reproducible integration failure -> `0` failures** with zero changes to `validate_canonical_identifier` grammar.

## Governing Decisions

| Decision | Constraint for this specification |
| --- | --- |
| Signed claims over ID prefixes | Token kind, project binding, issuance timestamp, and revocation authority come strictly from verified signed claims, never from `session:` prefixes or UUID formatting. |
| Bounded legacy compatibility | Freeze an explicit bounded compatibility window for existing signed URL-safe/named/session token IDs before enabling strict UUIDv4 validation; never rewrite a verified token ID into a synthetic principal. |
| Disjoint Router scope | Narrow Router scopes to exact identity/validation/trace files (`runtime_evidence_identity.py`, `runtime_evidence_setup.py`, `trace_persistence.py`, `evidence_validation.py`, `run_evidence.py`) so `P-309` (`agent.py`, `astream_tracer_replay.py`, `stream.py`) executes in parallel without overlap. |

## Tasks in this milestone

### task: canonical-token-identity-contract

```yaml
task_ref: canonical-token-identity-contract
target: Define and integrate the shared UUID token identity and signed token-kind contract at Core issuance and serialization boundaries
scope:
- packages/core/src/contextunity/core/tokens.py
- packages/core/src/contextunity/core/token_utils/
- packages/core/src/contextunity/core/engram_service_binding.py
- packages/core/tests/test_tokens.py
- docs/architecture/security-model.md
tags:
- default
invariants:
- INV-TOKEN-UUID
- INV-TOKEN-AUTHORITY
- INV-TOKEN-CRYPTOGRAPHY
acceptance_criteria:
- GIVEN root, session, and service issuance WHEN a token is minted THEN its token_id is a canonical lowercase UUIDv4 and the token kind is a verified signed claim.
- GIVEN a URL-safe, named, or structured legacy token_id WHEN verified under the frozen old-token policy THEN it is accepted only inside the bounded compatibility window and is never rewritten into a synthetic principal.
contract_revision: 1
status: completed
receipt:
  run_id: P-001-20261231161452-1397201-1
  node_cursor: root:canonical-token-identity-contract.deliver
  gate_id: deliver
  worker_id: deliver-p001-t1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 4a91c255ef5de8a92cbf9823886ee8854af93eae
  committed_oid: ff2a99742983298d33b509ac404a96b60318ac3e
  accepted_at: 2026-12-31T17:15:11.898Z
  need_proofs:
    canonical-token-identity-contract.quick_fix:
      check_results:
      - domain: code
        check: diff_bounds
        passed: true
        summary: 'code.diff_bounds passed: 11/200 changed lines against ''build'''
        diagnostics: []
        execution_digest_salt: against=build;base=ff7914dda2bdce0c4e01df66422e4bd3080025d3;candidate=4a91c255ef5de8a92cbf9823886ee8854af93eae;max=200;allow_new=false
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (29 warning(s), 139 rule(s) evaluated)
        diagnostics:
        - '[edit_pulse.new_file] packages/core/src/contextunity/core/token_utils/identity.py:1 — new file absent at the baseline'
        - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/token_utils/identity.py:31 — new public callable `new_token_id`'
        - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/token_utils/identity.py:36 — new public callable `is_canonical_token_id`'
        - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/token_utils/identity.py:41 — new public callable `validate_canonical_token_id`'
        - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/token_utils/identity.py:48 — new public callable `is_admitted_legacy_token_id`'
        - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/token_utils/identity.py:56 — new public callable `validate_wire_token_id`'
        - '[xray.reuse_hint] packages/core/src/contextunity/core/token_utils/contracts.py:109: reuse_hint (67% similar): ''header_value'' resembles ''_normalize_auth_header'' at packages/core/src/contextunity/core/grpc_metadata.py:24 (1 inbound callers) — `def _normalize_auth_header(value: str | bytes | object) -> str:`'
        - '[xray.cochange] untouched sibling ''packages/core/tests/test_auth_posture.py'' relates to ''packages/core/tests/test_tokens.py'' (8 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''packages/core/tests/test_permissions.py'' relates to ''packages/core/tests/test_tokens.py'' (7 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/shield/test_pki_handler_inproc.py'' relates to ''packages/core/tests/test_tokens.py'' (7 shared commits/callees)'
        execution_digest_salt: index_generation=01255b2c66f9b6d0b01b73b3b44c8f0643a2ab0fb2514a09c4caa6c798327edc;live_files_digest=017aa202fe7420cfbd216f6b4ce139742b0a048ffaae664a85786cfba9a2c36e
  rollup:
    verified_invariants:
      applicable:
      - INV-TOKEN-UUID
      - INV-TOKEN-AUTHORITY
      - INV-TOKEN-CRYPTOGRAPHY
      verified: []
```

Inventory root, delegated, session, and service issuance and public consumers.
Freeze canonical UUIDv4 validation, explicit signed session discrimination,
service identity/cache semantics, and the bounded old-token policy in Contract.
Use existing shared types and native ContextUnity exceptions. Extend existing
tests to prove real signed serialization and verification, attenuation identity,
malformed input rejection, and the chosen compatibility boundary.

### task: shield-uuid-session-authority

```yaml
task_ref: shield-uuid-session-authority
target: Issue UUID session token identities while preserving session renewal, rotation, and revocation authority through signed claims
scope:
- services/shield/src/contextunity/shield/service/handlers/pki_session.py
- services/shield/src/contextunity/shield/service/handlers/pki_policy.py
- packages/core/src/contextunity/core/security/backend_resolver.py
- packages/core/src/contextunity/core/auth_posture.py
- packages/core/tests/test_security.py
- packages/core/tests/test_auth_posture.py
- services/shield/tests/test_pki.py
- tests/integration_inproc/shield/test_pki_handler_inproc.py
- tests/integration_inproc/test_router_registration_push.py
- docs/architecture/security-model.md
depends_on:
- canonical-token-identity-contract
tags:
- default
invariants:
- INV-TOKEN-UUID
- INV-TOKEN-AUTHORITY
- INV-TOKEN-ATTENUATION
acceptance_criteria:
- GIVEN two session issuances for one project at the same clock second WHEN issued THEN they receive distinct UUIDs and both pass renewal, rotation, and revocation checks through signed claims.
- GIVEN a revoked parent, per-token revocation, project-epoch revocation, expiry, project mismatch, or tampered signed kind WHEN verified THEN verification fails closed regardless of token_id format.
contract_revision: 2
status: completed
receipt:
  run_id: P-001-20261231161452-1397201-1
  node_cursor: root:shield-uuid-session-authority.deliver
  gate_id: deliver
  worker_id: deliver-p001-t2
  claim_revision: 1
  contract_revision: 1
  candidate_tree: ed0836f02257ec32594db68a57a9a5ecdf5821fa
  committed_oid: eb4fa8b7512f1d988a77e55b2ebd208bc6d22e63
  accepted_at: 2026-12-31T18:16:38.384Z
  need_proofs:
    shield-uuid-session-authority.quick_fix:
      check_results:
      - domain: code
        check: diff_bounds
        passed: true
        summary: 'code.diff_bounds passed: 74/200 changed lines against ''build'''
        diagnostics: []
        execution_digest_salt: against=build;base=1fee599059bc5dcda0f61fade33c272b86014242;candidate=ed0836f02257ec32594db68a57a9a5ecdf5821fa;max=200;allow_new=false
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (8 warning(s), 139 rule(s) evaluated)
        diagnostics:
        - '[xray.cochange] untouched sibling ''packages/core/src/contextunity/core/security/interceptors.py'' relates to ''packages/core/tests/test_security.py'' (12 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/shield/test_session_renewal_security_inproc.py'' relates to ''tests/integration_inproc/shield/test_pki_handler_inproc.py'' (9 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''packages/core/tests/test_tokens.py'' relates to ''packages/core/tests/test_auth_posture.py'' (8 shared commits/callees)'
        execution_digest_salt: index_generation=1f3c4a11da6a930057d8a1d9c8725e04e09221f7d0c145982f1bf57bc6a935cf;live_files_digest=8e024206af5f1500fe1c3acbb39779d11de62ba9fffd22a93e508f333517bd0d
  rollup:
    verified_invariants:
      applicable:
      - INV-TOKEN-UUID
      - INV-TOKEN-AUTHORITY
      - INV-TOKEN-ATTENUATION
      verified: []
```

Migrate all default and caller-supplied issuance paths under the shared contract.
Exercise the production signer, verifier, renewal, and rotation boundaries.
Extend existing tests for two issuances at the same clock time, revoked parent
denial, per-token revocation, project-epoch revocation using precise signed
issuance time, expiry, project mismatch, and signed-kind tampering. A plain UUID
replacement that bypasses any session check fails acceptance.

### task: service-and-runtime-token-identity

```yaml
task_ref: service-and-runtime-token-identity
target: Integrate UUID service issuance and platform consumers with stable service cache identity and correct runtime evidence behavior
scope:
- packages/core/src/contextunity/core/tokens.py
- packages/core/src/contextunity/core/engram_service_binding.py
- packages/core/src/contextunity/core/authz/
- packages/core/src/contextunity/core/sdk/identity.py
- packages/core/tests/test_engram_service_binding.py
- services/router/src/contextunity/router/service/registration_auth.py
- services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_identity.py
- services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_setup.py
- services/router/src/contextunity/router/service/mixins/execution/trace_persistence.py
- services/router/src/contextunity/router/modules/observability/evidence_validation.py
- services/router/src/contextunity/router/modules/observability/run_evidence.py
- services/router/tests/unit/test_runtime_evidence_identity.py
- services/brain/src/contextunity/brain/service/handlers/engrams.py
- services/brain/src/contextunity/brain/service/handlers/cell_write.py
- services/brain/tests/test_engram_service_binding.py
- services/worker/tests/test_brain_token.py
- tests/integration_inproc/brain/knowledge_handlers_support.py
- tests/integration_inproc/brain/test_knowledge_handlers_inproc.py
- tests/integration_inproc/test_router_registration_push.py
- tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py
extended_scope:
- path: packages/core/tests/test_tokens.py
  reason: test_tokens.py owns mint_service_token cache/issuance contracts (AC-1); UUIDv4/kind/cache cases extend TestServiceTokenTenants there
depends_on:
- canonical-token-identity-contract
- shield-uuid-session-authority
tags:
- default
invariants:
- INV-TOKEN-UUID
- INV-TOKEN-AUTHORITY
acceptance_criteria:
- GIVEN a cached service token WHEN reused THEN the stable service identity hits the cache, and a replacement issuance receives a new UUID.
- GIVEN a verified userless service token WHEN Router builds runtime evidence THEN the verified token_id is the principal and protected capture without user_id is denied before execution in both capture modes.
contract_revision: 5
status: completed
receipt:
  run_id: P-001-20261231161452-1397201-1
  node_cursor: root:service-and-runtime-token-identity.deliver
  gate_id: deliver
  worker_id: deliver-p001-t3
  claim_revision: 1
  contract_revision: 2
  candidate_tree: 9d13493be3e4c0e5f72dba59a377c2ab6e8ed9fa
  committed_oid: da899b73c9fe4e1b8abee58d0083e8180f43e9bf
  accepted_at: 2026-12-31T19:08:31.426Z
  need_proofs:
    service-and-runtime-token-identity.quick_fix:
      check_results:
      - domain: code
        check: diff_bounds
        passed: true
        summary: 'code.diff_bounds passed: 168/200 changed lines against ''build'''
        diagnostics: []
        execution_digest_salt: against=build;base=8b1c1e5c30b516bf42ef7ed90fb0cfee06a19822;candidate=9d13493be3e4c0e5f72dba59a377c2ab6e8ed9fa;max=200;allow_new=false
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (58 warning(s), 139 rule(s) evaluated)
        diagnostics:
        - |-
          [xray.reuse_hint] services/brain/src/contextunity/brain/service/handlers/engrams.py:125: reuse_hint (49% similar): 'SetTenantEngramAuthority' resembles 'CreateCellEdges' at services/brain/src/contextunity/brain/service/handlers/cell_edges.py:91 (0 inbound callers) — `async def CreateCellEdges(
                  self,
                  request: contextunit_pb2.ContextUnit,
                  context: grpc.ServicerContext,
              ) -> contextunit_pb2.ContextUnit:`
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/test_execute_tool_trace_evidence_inproc.py'' relates to ''tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py'' (23 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/test_graph_first_terminal_contract.py'' relates to ''tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py'' (15 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/brain/src/contextunity/brain/service/handlers/memory.py'' relates to ''services/brain/src/contextunity/brain/service/handlers/cell_write.py'' (12 shared commits/callees)'
        execution_digest_salt: index_generation=dc33ee8b022fa68ff6d26aeeb4928b54e6033cbe36c69c3c88f4946c4a22cdf1;live_files_digest=d619508139fe4a66c260177505b8ffbc622dc8a9f79add8cbd36aff8f2f648e6
  rollup:
    verified_invariants:
      applicable:
      - INV-TOKEN-UUID
      - INV-TOKEN-AUTHORITY
      verified: []
```

Trace service-token callers before editing and narrow the task Contract to exact
files and existing test modules. Preserve stable service cache lookup and
verified identity propagation while replacing named issuance IDs. Verify the
Engram UUID boundary and Router runtime evidence through real production calls.
Cover the observed URL-safe leading-character failure according to the agreed
old-token policy, without fabricating a user or weakening protected capture.

### task: principal-token-identity-alignment

```yaml
task_ref: principal-token-identity-alignment
target: Prove runtime principal propagation against the unified UUID token contract and its bounded old-token policy without changing the principal validation grammar
scope:
- services/router/src/contextunity/router/modules/observability/evidence_validation.py
- services/router/src/contextunity/router/modules/observability/run_evidence.py
- services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_identity.py
- services/router/tests/unit/test_runtime_evidence_identity.py
- tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py
- docs/architecture/debug_observability_baseline.md
depends_on:
- canonical-token-identity-contract
- shield-uuid-session-authority
- service-and-runtime-token-identity
tags:
- default
invariants:
- INV-TOKEN-UUID
acceptance_criteria:
- GIVEN UUID issuance and the old-token policy WHEN a verified token without user_id reaches validate_canonical_identifier THEN DEF-002 no longer reproduces and the validator grammar is unchanged.
- GIVEN a malformed principal id WHEN validated THEN it is rejected; user principal ids keep their own contract.
contract_revision: 1
status: completed
receipt:
  run_id: P-001-20261231161452-1397201-1
  node_cursor: root:principal-token-identity-alignment.deliver
  gate_id: deliver
  worker_id: deliver-p001-t4
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 22181f779275bebf5c83742cefb0013918efcd4c
  committed_oid: bb3ef7733e021abfe846852f9726a058a049ee20
  accepted_at: 2026-12-31T19:46:56.017Z
  rollup:
    verified_invariants:
      applicable:
      - INV-TOKEN-UUID
      verified: []
```

Resolve `DEF-002` (where a verified token without `user_id` whose `token_id` begins with `_` or `-` is rejected by `validate_canonical_identifier`)
after UUID issuance and its old-token policy are defined. User principal IDs
retain their own contract; migrating token IDs does not make user IDs UUID-only.
Preserve verified principal values verbatim and extend existing identity and RPC
tests for supported IDs, malformed IDs, ordinary service traces, and both
protected-capture denials without a user. This task changes no production
principal validation grammar: UUID issuance plus the old-token policy close
DEF-002, and the extended tests prove it.

## Acceptance and delivery evidence

- All newly issued platform token IDs have the same canonical UUIDv4 contract;
  no issuer retains an alternative default format.
- Signed serialization, verification, attenuation, service-cache reuse and
  replacement issuance work through production callers in each applicable
  authentication posture.
- Session renewal, rotation, expiry, project/tenant checks, permission narrowing,
  individual revocation, and project-epoch revocation retain fail-closed proof.
- The old-token policy is explicit, bounded, and tested; rollout cannot silently
  invalidate credentials or skip a security check based on their ID format.
- Ordinary service execution emits evidence with the verified principal and
  `effective_user_id = None`; protected capture without a user is denied before
  execution for both capture modes.
- Extend existing tests for these fixes. Follow `TESTS.md`, owner instructions,
  Core contract/security guards, the ordinary pre-push gate, and independent
  review. Record exact commands and results with each task; this planned
  milestone contains no implementation or completion evidence.
