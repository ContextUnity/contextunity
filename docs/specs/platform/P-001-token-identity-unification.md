---
id: P-001
title: Platform token identity unification
spec: contract
doc_type: contract
status: planned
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
| Core root token | `secrets.token_urlsafe(32)` | [tokens.py](../../../packages/core/src/contextunity/core/tokens.py), `TokenBuilder.mint_root` |
| Shield delegation root | Caller-provided ID or `secrets.token_urlsafe(16)`; no request-path caller, deleted by [S-003](../shield/S-003-shield-service-hardening.md) | `services/shield/src/contextunity/shield/delegation.py` |
| Shield session | `session:<project_id>:<integer timestamp>` | [pki_session.py](../../../services/shield/src/contextunity/shield/service/handlers/pki_session.py) |
| Core service token | Caller-provided stable name, also used by the service-token cache | [tokens.py](../../../packages/core/src/contextunity/core/tokens.py), `mint_service_token` |
| Engram service binding | Requires a UUID token ID | [engram_service_binding.py](../../../packages/core/src/contextunity/core/engram_service_binding.py), `EngramServiceBinding.validate_token_claims` |

### Observed failure in R-102

A URL-safe generated token ID can begin with `_` or `-`. Router selects the
verified `token_id` as the service principal when `user_id` is absent, then
constructs `ExecutionIdentity`. Its `principal_id` passes through
`validate_canonical_identifier`, whose grammar requires an initial ASCII letter
or digit. Consequently, a legitimately issued and verified token can fail
runtime evidence construction because of its random first character.

Sources: [runtime_evidence_identity.py](../../../services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_identity.py)
and [evidence_validation.py](../../../services/router/src/contextunity/router/modules/observability/evidence_validation.py).
The observed integration failure is
`test_execute_tool_rpc_persists_redacted_trace_and_requires_trace_write[service-best-effort-capture-denied]`
in [test_runtime_evidence_trace_roundtrip.py](../../../tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py):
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

Apply [ADR-0017](../../adr/0017-auth-runtime-postures-and-signed-project-binding.md)
and the [security model](../../architecture/security-model.md). Preserve the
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
[backend_resolver.py](../../../packages/core/src/contextunity/core/security/backend_resolver.py),
[pki_session.py](../../../services/shield/src/contextunity/shield/service/handlers/pki_session.py),
and [pki_policy.py](../../../services/shield/src/contextunity/shield/service/handlers/pki_policy.py).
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
contract_revision: 1
max_net_loc: 380
target: Define and integrate the shared UUID token identity and signed token-kind contract at Core issuance and serialization boundaries
depends_on: []
scope:
- packages/core/src/contextunity/core/tokens.py
- packages/core/src/contextunity/core/token_utils/
- packages/core/src/contextunity/core/engram_service_binding.py
- packages/core/tests/test_tokens.py
- docs/architecture/security-model.md
tags: [default]
status: planned
invariants:
- INV-TOKEN-UUID
- INV-TOKEN-AUTHORITY
- INV-TOKEN-CRYPTOGRAPHY
acceptance_criteria:
- "GIVEN root, session, and service issuance WHEN a token is minted THEN its token_id is a canonical lowercase UUIDv4 and the token kind is a verified signed claim."
- "GIVEN a URL-safe, named, or structured legacy token_id WHEN verified under the frozen old-token policy THEN it is accepted only inside the bounded compatibility window and is never rewritten into a synthetic principal."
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
contract_revision: 2
max_net_loc: 420
target: Issue UUID session token identities while preserving session renewal, rotation, and revocation authority through signed claims
depends_on:
- canonical-token-identity-contract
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
tags: [default]
status: planned
invariants:
- INV-TOKEN-UUID
- INV-TOKEN-AUTHORITY
- INV-TOKEN-ATTENUATION
acceptance_criteria:
- "GIVEN two session issuances for one project at the same clock second WHEN issued THEN they receive distinct UUIDs and both pass renewal, rotation, and revocation checks through signed claims."
- "GIVEN a revoked parent, per-token revocation, project-epoch revocation, expiry, project mismatch, or tampered signed kind WHEN verified THEN verification fails closed regardless of token_id format."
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
contract_revision: 5
max_net_loc: 460
target: Integrate UUID service issuance and platform consumers with stable service cache identity and correct runtime evidence behavior
depends_on:
- canonical-token-identity-contract
- shield-uuid-session-authority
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
tags: [default]
status: planned
invariants:
- INV-TOKEN-UUID
- INV-TOKEN-AUTHORITY
acceptance_criteria:
- "GIVEN a cached service token WHEN reused THEN the stable service identity hits the cache, and a replacement issuance receives a new UUID."
- "GIVEN a verified userless service token WHEN Router builds runtime evidence THEN the verified token_id is the principal and protected capture without user_id is denied before execution in both capture modes."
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
contract_revision: 1
max_net_loc: 220
target: Prove runtime principal propagation against the unified UUID token contract and its bounded old-token policy without changing the principal validation grammar
depends_on:
- canonical-token-identity-contract
- shield-uuid-session-authority
- service-and-runtime-token-identity
scope:
- services/router/src/contextunity/router/modules/observability/evidence_validation.py
- services/router/src/contextunity/router/modules/observability/run_evidence.py
- services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_identity.py
- services/router/tests/unit/test_runtime_evidence_identity.py
- tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py
- docs/architecture/debug_observability_baseline.md
tags: [default]
status: planned
invariants:
- INV-TOKEN-UUID
acceptance_criteria:
- "GIVEN UUID issuance and the old-token policy WHEN a verified token without user_id reaches validate_canonical_identifier THEN DEF-002 no longer reproduces and the validator grammar is unchanged."
- "GIVEN a malformed principal id WHEN validated THEN it is rejected; user principal ids keep their own contract."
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
