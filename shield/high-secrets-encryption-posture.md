# Secrets & Encryption Posture (Enterprise)

## Problem Statement

Enterprise deployments need a consistent posture:
- secrets are stored, accessed, rotated, and audited correctly,
- encryption boundaries are explicit (at rest, in transit, in logs/traces),
- “break-glass” is documented and monitored.

## Target Architecture

### A. Secret sources

- **Secret Manager (or equivalent)** is the default source for sensitive configuration.
- Environment variables are allowed only for:
  - non-sensitive feature flags
  - references (secret names/versions), never the secret values

### B. Least privilege + audited access

- Workloads read only the secrets they need.
- Secret reads are auditable and searchable by:
  - service identity
  - environment
  - trace id (where possible via structured logs)

### C. Rotation and break-glass

- Every secret has a rotation policy and playbook.
- Break-glass access is:
  - explicit
  - time-bounded
  - monitored
  - followed by immediate rotation

## Implementation Steps

### Phase 1 — Define naming + ownership conventions

- Define secret naming convention:
  - `<env>/<system>/<component>/<name>`
- Define owners and rotation cadences per secret type:
  - signing
  - database credentials
  - third-party API keys

### Phase 2 — Access patterns and config plumbing

- Standardize access layer (adapter) so app code does not scatter SDK calls.
- Enforce “no direct `os.environ` for settings” where applicable (use config abstractions).
- Require explicit allowlist of secret names per service.

### Phase 3 — Encryption boundaries

- In transit: TLS everywhere (service-to-service and to managed services).
- At rest: managed encryption (cloud-provider defaults) plus KMS/HSM where required.
- In logs/traces:
  - redact secrets and secret-like patterns
  - never log raw tokens/credentials
  - store only hashes/ids of sensitive blobs if needed

### Phase 4 — Rotation automation + alerts

- Automated rotation where feasible (db creds, API keys).
- Alert on:
  - unusual read patterns
  - access from unexpected identities/environments
  - failed decrypt/sign operations that may indicate drift

## Security Considerations

- Avoid long-lived shared secrets; prefer workload identity where possible.
- Minimize blast radius:
  - per-environment separation
  - per-service separation
- Keep “secret material” out of:
  - source repo
  - config files
  - prompts
  - traces

## Testing Strategy

- Unit tests:
  - redaction utilities catch obvious secret patterns
  - config refuses “secret in env var value” in prod mode (if policy enforced)
- Staging drills:
  - rotate a representative secret
  - validate rollback behavior

## Success Criteria

- All production secrets come from Secret Manager (or equivalent)
- Access is least-privilege and audited
- Rotation playbooks exist and are exercised
- No secret material appears in logs/traces (validated by tests + spot checks)

## Related Plans

- `/home/oleksii/Projects/contextrouter-plan/security/high-enterprise-security-controls.md`
- `contextrouter-plans/pro/high-observability-provenance-tracing.md`

