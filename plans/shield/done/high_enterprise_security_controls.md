# Enterprise Security Controls (KMS/Secret Manager/Network Perimeters)

## Overview

This plan collects **enterprise-only** security controls that are intentionally **not required** by ContextRouter core plans.

It covers:
- **Key management** backed by **KMS/HSM**
- **Secret storage** in **Secret Manager**
- **Network perimeters** (e.g., VPC Service Controls)
- **Operational controls** (rotation, audit, break-glass)

Core plans should reference this document instead of embedding enterprise assumptions.

---

## Security-by-Design Invariants (Enterprise)

### A. Keys Never Leave KMS/HSM
- Signing keys (e.g., Biscuit root token signing) are **KMS/HSM-backed**.
- The application receives **signing capability** (API) rather than raw private key material.
- Key rotation is supported via `kid` and multi-key verification during transition.

### B. Secrets Live in a Managed Secret Store
- Production secrets are stored in **Secret Manager** (or equivalent).
- Access to secrets is **audited**, **least-privilege**, and **time-bound** where possible.
- No secrets are stored in config files; environment variables are used only for non-sensitive toggles.

### C. Network Perimeters Prevent Lateral Movement
- Sensitive cloud services used by RAG/ingestion are placed inside a **network perimeter** (e.g., VPC Service Controls).
- Egress is explicitly controlled; only allowlisted destinations are reachable.

### D. Break-Glass Is Explicit
- Any fallback to long-lived keys is **break-glass**:
  - approved,
  - time-bounded,
  - monitored,
  - rotated immediately after use.

---

## Implementation Outline

### 1) Biscuit Signing Backend (KMS/HSM)
- Add a signing backend abstraction:
  - `local` (dev/test only)
  - `kms` (enterprise production)
- Configuration is by **key id** (`kid`), not raw key material.

### 2) Secret Manager Integration
- Define a standard secret naming convention.
- Bind service identities to secrets with least privilege.
- Add rotation playbooks and alerting for access anomalies.

### 3) Network Perimeter / VPC Service Controls
- Place storage and ML/search services used for RAG corpora inside the perimeter.
- Ensure workloads run with identities permitted inside the perimeter.
- Add “break-glass” procedures for incident response.

### 4) Observability / Audit
- Centralize audit logs (redacted).
- Add alerting for:
  - unusual secret reads,
  - token/signing failures,
  - high error rates and auth anomalies.

---

## Success Criteria

- Signing keys are never exposed to application runtime in production.
- Secrets are not stored in config files or repo; secret reads are auditable.
- Network perimeter blocks unexpected access paths by default.
- Rotation procedures are documented and exercised.


