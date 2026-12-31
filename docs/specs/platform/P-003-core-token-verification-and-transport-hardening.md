---
id: P-003
title: Core Token Verification, Signed-Claim Authority, and gRPC Transport Hardening
doc_type: contract
status: planned
services:
- core
- cli
- django
release: '0.6'
depends_on:
- P-001
- P-310
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/security/backend_resolver.py
- packages/core/src/contextunity/core/signing/
- packages/core/src/contextunity/core/permissions/validation.py
- packages/core/src/contextunity/core/grpc_utils.py
- packages/core/src/contextunity/core/config/models.py
- packages/core/src/contextunity/core/security/interceptors.py
- packages/core/src/contextunity/core/token_utils/http.py
- packages/cli/src/contextunity/cli/auth.py
- packages/django/src/contextunity/django/client.py
- packages/core/tests/security/
- packages/core/src/contextunity/core/token_utils/contracts.py
- packages/core/tests/test_tokens.py
- packages/core/tests/test_permission_attenuation.py
- packages/core/tests/test_grpc_utils.py
- packages/core/tests/test_config.py
invariants:
- 'INV-CORE-VERIFIER-FRESHNESS: Session verifier keys and Shield session tokens are cached with a bounded TTL; rotated or revoked keys stop verifying within that TTL, and unknown key ids hit a bounded negative cache before any Shield lookup.'
- 'INV-CORE-SIGNED-CLAIM-AUTHORITY: The key id, expiry, and project binding of a token are covered by its signature and parsed into a closed typed payload; no default-on legacy flag lets an unbound token relabel its project.'
- 'INV-CORE-ATTENUATION-NO-WIDENING: Permission attenuation only narrows; an ancestor permission never grants an arbitrary descendant scope it does not name.'
- 'INV-CORE-TRANSPORT-POSTURE: Non-loopback binds without TLS fail closed outside explicit local dev, every outgoing RPC carries a deadline, and only idempotent methods retry.'
---

# Core Token Verification, Signed-Claim Authority, and gRPC Transport Hardening

## Outcome and Purpose

Close the non-critical Core security and correctness findings from the
2026-12-03 audit (`K1`–`K3`, `K5`–`K9`, `K11`, `K12`) before 0.7 services build
on Core tokens and transport. [P-001](archive/P-001-token-identity-unification.md) owns
token identity; this milestone owns verifier freshness, signed-claim coverage,
permission attenuation, and transport posture.

The token-verification expiry/revocation hotfix of 2026-12-03 (audit `C4`)
touches `token_utils/http.py`, `token_utils/grpc.py`, and
`token_utils/serialization.py`. Re-verify those files before the first claim;
this milestone does not re-admit that fix.

Authority: [ADR-0017](../../adr/0017-auth-runtime-postures-and-signed-project-binding.md),
[security model](../../architecture/security-model.md).

---

## Tasks in this milestone

### task: token-verification-and-session-caching

```yaml
task_ref: token-verification-and-session-caching
target: "Bound verifier-key and session-token caches with TTL and negative caching, reuse one Redis client, preserve cancellation, and collapse the duplicate verifier resolvers into one owner"
contract_revision: 1
depends_on:
  - P-001:shield-uuid-session-authority
  - P-310:django-asgi-wsgi-lifespan-and-bounded-reads
tags: [default]
scope:
  - packages/core/src/contextunity/core/security/backend_resolver.py
  - packages/core/src/contextunity/core/security/interceptors.py
  - packages/core/src/contextunity/core/signing/session.py
  - packages/core/src/contextunity/core/token_utils/http.py
  - packages/cli/src/contextunity/cli/auth.py
  - packages/django/src/contextunity/django/client.py
  - packages/core/tests/security/
status: planned
invariants:
  - "INV-CORE-VERIFIER-FRESHNESS"
acceptance_criteria:
  - "K1 (security/backend_resolver.py:53-62,291): GIVEN a session verifier key rotated or revoked in Shield WHEN the TTL elapses THEN tokens signed with the old key fail verification without a process restart."
  - "K7 (signing/session.py:52-82): GIVEN repeated outgoing RPCs for one project WHEN a valid cached session token exists THEN no synchronous IssueSessionToken call runs on the event loop."
  - "K8 (interceptors.py:206 + backend_resolver): GIVEN unauthenticated requests carrying unknown key ids WHEN repeated THEN at most one Shield lookup per kid per negative-cache TTL occurs."
  - "K9 (backend_resolver.py:163-235): GIVEN many RPCs WHEN resolving keys THEN one pooled Redis client is reused and asyncio.CancelledError propagates."
  - "K12 (http.py vs backend_resolver.py; kid->authority->binding block at interceptors.py:219, http.py:221, cli/auth.py:72, django/client.py:62): GIVEN the Core verifier WHEN audited THEN one resolver owns kid -> authority -> binding resolution and every caller uses it."
subtasks:
  - subtask_ref: bounded-verifier-and-session-caches
    title: "Add TTL and negative caching to verifier and session-token resolution with a shared Redis client"
  - subtask_ref: single-verifier-resolver-owner
    title: "Collapse the HTTP and gRPC verifier resolvers into one owner and migrate the four kid->binding call sites"
```

### task: signed-token-claim-coverage

```yaml
task_ref: signed-token-claim-coverage
target: "Bind the key id into the HMAC signature, retire the default-on legacy project-binding migration flag, and make the token payload contract strictly typed with mandatory expiry"
contract_revision: 1
depends_on:
  - P-001:canonical-token-identity-contract
tags: [default]
scope:
  - packages/core/src/contextunity/core/signing/hmac.py
  - packages/core/src/contextunity/core/token_utils/contracts.py
  - packages/core/tests/test_tokens.py
status: planned
invariants:
  - "INV-CORE-SIGNED-CLAIM-AUTHORITY"
acceptance_criteria:
  - "K2 (signing/hmac.py:54,80): GIVEN a token whose kid is swapped after signing, or an unbound token presented for another project WHEN verified THEN verification fails closed; LEGACY_PROJECT_BINDING_MIGRATION_ENABLED no longer defaults to true."
  - "K11 (token_utils/contracts.py): GIVEN a token payload without exp_unix or with unknown or mistyped fields WHEN parsed THEN parsing fails closed."
```

### task: permission-attenuation-closure

```yaml
task_ref: permission-attenuation-closure
target: "Restrict ancestor attenuation so a parent permission cannot mint arbitrary descendant scopes"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - packages/core/src/contextunity/core/permissions/validation.py
  - packages/core/tests/test_permission_attenuation.py
status: planned
invariants:
  - "INV-CORE-ATTENUATION-NO-WIDENING"
acceptance_criteria:
  - "K3 (permissions/validation.py:36-53): GIVEN a token holding tools:register WHEN it attenuates to tools:register:<any-name> not named by policy THEN attenuation is rejected; explicit narrowing to a named subset passes."
```

### task: grpc-transport-posture-and-retry-safety

```yaml
task_ref: grpc-transport-posture-and-retry-safety
target: "Guard non-loopback plaintext binds, add default deadlines to every outgoing RPC, and restrict retries to idempotent methods"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - packages/core/src/contextunity/core/config/models.py
  - packages/core/src/contextunity/core/grpc_utils.py
  - packages/core/tests/test_grpc_utils.py
  - packages/core/tests/test_config.py
status: planned
invariants:
  - "INV-CORE-TRANSPORT-POSTURE"
acceptance_criteria:
  - "K5 (config/models.py:177,304): GIVEN TLS disabled and bind address 0.0.0.0 outside explicit local dev WHEN service config resolves THEN startup fails closed with ConfigurationError."
  - "K6 (grpc_utils.py:170-183): GIVEN a non-idempotent RPC returning INTERNAL WHEN the client handles it THEN no retry happens, and every outgoing call carries a configured deadline."
```
