# Advanced Key Management: KMS/HSM-backed Signing + Rotation (Enterprise)

## Problem Statement

Enterprise deployments must ensure:
- signing keys **never leave** KMS/HSM,
- signing operations are **audited**,
- rotation is safe and routine (via `kid`),
- break-glass paths are explicit and time-bounded.

## Target Architecture

### A. Signing backend abstraction

Support:
- `local` (dev/test only; ephemeral keys allowed)
- `kms` (prod enterprise; sign/verify by `kid`)

### B. Rotation model (`kid`)

- Token header (or metadata) includes `kid`
- Verifier supports:
  - current `kid` + previous `kid` during rotation window
  - “disable old key” without downtime

### C. Auditability

- Every sign operation produces an audit event:
  - `kid`, service identity, trace id, environment, timestamp
- Verification failures are logged (redacted), with reason codes.

## Implementation Steps

### Phase 1 — Define interfaces and config

- Define a `SigningBackend` interface:
  - `sign(payload: bytes, kid: str) -> bytes`
  - `verify(token: bytes) -> VerifiedToken` (uses embedded `kid`)
- Configuration by reference:
  - `SIGNING_BACKEND=kms|local`
  - `SIGNING_KEY_ID=<kid>`
  - `SIGNING_ALLOWED_KIDS=<kid1,kid2,...>` (verification allowlist)

### Phase 2 — KMS/HSM implementation

- Use KMS asymmetric keys (HSM-backed where required).
- Ensure the runtime only has:
  - `sign` permission for the active key
  - `getPublicKey` (or equivalent) permission for allowed verification keys

### Phase 3 — Rotation playbook

- Create a standard rotation procedure:
  - create new key version / new key (`kid_new`)
  - deploy with `SIGNING_KEY_ID=kid_new` and `SIGNING_ALLOWED_KIDS=kid_new,kid_old`
  - monitor verification failure rate
  - remove `kid_old` from allowlist after window
- Exercise rotation in a staging environment.

### Phase 4 — Break-glass

- Document “break-glass” only for emergencies:
  - explicit approval
  - time-bounded access
  - mandatory post-incident rotation
  - alerting on usage

## Security Considerations

- Prefer KMS/HSM to avoid private key material in:
  - environment variables
  - filesystem mounts
  - application memory beyond request-scoped buffers
- Ensure:
  - least privilege IAM
  - per-environment key separation
  - tenant isolation where applicable (by policy, not by key explosion)

## Testing Strategy

- Unit tests:
  - `kid` parsing/selection
  - allowlist behavior
  - rotation window verification
- Integration tests (staging):
  - sign via KMS, verify in service, rotate, verify old+new

## Success Criteria

- Production can sign without any private key material in runtime
- Rotation via `kid` is documented and exercised
- Signing/verification is auditable and searchable by `trace_id`

## Related Plans

- `/home/oleksii/Projects/contextrouter-plan/security/high-enterprise-security-controls.md`
- `/home/oleksii/Projects/contextrouter-plan/security/high-contextrouter-rag-security.md`

