# Temporary Shield Closure Plan

Live source, Git history, focused regressions, and current Code Map are authority.
This temporary plan tracks execution only; it replaces no product contract.

## Completed Confirmed Defects

| Owner | Defect | Required invariant | Evidence status |
| --- | --- | --- | --- |
| `token_hash.verify_admin_token_hash` | Malformed PBKDF2 record could raise or verify noncanonical fields | Every malformed salted record returns `False`; valid PBKDF2 and legacy SHA-256 rows retain expected behavior | Fixed; mutation and independent review PASS |
| `signing.kms.KmsBackend.verify` | Valid signature with non-active `kid` could verify | Parsed `kid` equals configured active key before KMS verification | Fixed; mutation and independent review PASS |
| `secrets.sqlite_store.SqliteSecretStore.list` | Expired latest secret metadata leaked through list | Latest non-deleted expired secret is absent; older version does not reappear | Fixed; SQLite mutation and independent review PASS |
| `firewall.shield.Shield.check` | Blocked raw user input logged | Logs expose only safe decision metadata, never prompt content | Fixed; red baseline and mutation evidence; behavior review PASS |

## Open Owner Clusters

### 1. Audit Preview Redaction

- Owner: `services/shield/src/contextunity/shield/audit.py:AuditTrail`.
- Finding: `input_preview` is truncated but persisted/logged verbatim.
- Invariant: sensitive user input never reaches JSONL or structured logs; operation, outcome, tenant/project and safe decision metadata remain observable.
- Required proof: public audit call with sensitive sentinel; assert sentinel absent from JSONL and structured capture; reason/operation metadata preserved; mutation reintroducing preview fails.

### 2. Public RPC Transport And Decrypt Denial

- Owners: Shield gRPC composition/interceptors plus `ShieldService.Decrypt`.
- Findings: hand-written `ServicerContext` fakes bypass interceptors/status propagation; no public Decrypt cross-project/cross-tenant denial/non-disclosure proof.
- Invariant: production in-process gRPC path binds verified token, maps abort status correctly, and forbids decrypting ciphertext outside caller tenant/project without revealing plaintext.
- Required proof: real in-process server/channel, verified metadata, allowed Encrypt/Decrypt round-trip, denied Decrypt with status and no plaintext, interceptor metadata/status path.

### 3. Master-Key Rotation Lifecycle

- Owner: `admin.rotate_master_key_db` and CLI entrypoint.
- Finding: re-encryption lifecycle has no executable contract.
- Invariant: valid rotation preserves secrets, HMAC and private keys under new key; old key cannot read rotated database; failure preserves recoverable state and CLI exposes failure without secret leakage.
- Required proof: real SQLite lifecycle and CLI failure path; old/new key readback; encryption-at-rest inspection; failure mutation or injected safe boundary failure.

### 4. Trace Artifact Tamper Matrix

- Owner: `TraceArtifactProtector.unprotect`.
- Finding: tests cover one identity field and ciphertext only.
- Invariant: any authenticated identity/binding field, purpose, artifact ID, ciphertext or digest tamper rejects.
- Required proof: parameterized public envelope mutations for tenant, project, trace, graph run, invocation, provider attempt, artifact ID, purpose, ciphertext and digest.

### 5. Telemetry Public Seam

- Owner: `telemetry.shield_span`, `InstrumentedShield`.
- Finding: copied local OpenTelemetry fake stack/reload-patching remains.
- Invariant: tests use the narrowest real public tracing seam and preserve no-op/recording name, attributes and block event behavior without implementation-shaped fakes.
- Required proof: typed recorder behind the public tracer boundary or supported exporter; no module reload/patch stack; mutation of event/name/attrs fails.

## Execution Order And Gates

1. Complete one owner cluster at a time: audit, transport/Decrypt, rotation, trace, telemetry.
2. Before each edit: current Code Map owner/impact evidence, live-source confirmation, focused collect baseline and mutation matrix.
3. After each edit: focused regression, mutation evidence, Ruff, BasedPyright, `git diff --check`, Code Map refresh, independent review.
4. After all clusters: full Shield suite, architecture conformance, current Code Map, three-domain final review (auth/RPC; persistence/PKI; firewall/observability).
5. Shield is closed only when every row above is fixed or explicitly disproved by current source and final review has no material finding.
