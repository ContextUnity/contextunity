# ContextShield — Agent instructions

Security layer: AI Firewall, policy engine, compliance checker, audit trail, token signing backends.

- **Entry**: `services/contextshield/`
- **Key modules**:
  - `firewall/` — AI Firewall with pluggable validators (injection, jailbreak, PII)
  - `policy.py` — PolicyEngine with composable conditions (Permission, Tenant, Operation, Context)
  - `compliance.py` — HIPAA/GDPR compliance checker
  - `audit.py` — AuditTrail with event logging
  - `signing/` — Ed25519 and KMS signing backends
  - `delegation.py` — Token delegation chains
  - `revocation.py` — Token revocation lists
  - `middleware.py` — Request/response middleware
  - `tls.py` — gRPC TLS configuration
- **Tests**: `uv run --package contextshield pytest`
- **Docs**:
  - plans: `plans/shield/`
  - security architecture: `docs/security_architecture.md`
  - service reference: `services/contextshield/contextshield-fulldoc.md`
- **Trackers**:
  - plans: `plans/readme.md`
  - doc sync: `plans/documentation_alignment_matrix.md`
