---
id: BKL-CORE-007
title: "contextunity-auth — human user management, invites, RBAC, and audited admin workflows"
doc_type: backlog
status: planned
services:
  - core
  - shield
  - forge
kind: deferred
priority: medium
problem: "Multi-user production deployments need human account management, invites, login/SSO sessions, RBAC roles, and audited admin approval workflows without turning Forge into a token-minting authority."
trigger: "Promote when multi-user operator/customer accounts are required beyond single-operator Shield/local auth postures."
depends_on:
  - P-001
  - S-002
owners:
  - services/shield/
  - services/forge/src/contextunity/forge/auth/
---

# contextunity-auth — human user management, invites, RBAC, and audited admin workflows

## Scope retained (Tier 3–4 product surface)

Platform auth postures (`ADR-0017`), `CU_PLATFORM_SECRET` vs `CU_PROJECT_SECRET` separation, `ProjectBound`/`PlatformBound` signed tokens, and Shield core cryptographic authority belong to Core/Shield milestones (`P-001`, Shield track) and are excluded here.

What remains for this future module/service:
- Human user accounts, invitations, credentials/SSO login, and session lifecycle backed by Shield-issued short-lived tokens.
- Project- and tenant-scoped RBAC role assignment and delegation (`allowed_tenants` and `admin:all` boundaries preserved).
- Audited elevated admin workflows recorded in Shield `SecurityAuditRecord` (never substituting Execution Trace/UDB for security audit).
- Optional UI/API surface consumed by Forge and host products while preserving the invariant that Forge never mints tokens.
