# ContextView Security Mitigation Overlay

> **Status**: IN PROGRESS (DEVELOPMENT ONLY)
> **Priority**: CRITICAL
> **Service**: contextunity.view

> [!WARNING]
> **Not in Production**: contextunity.view (the admin dashboard) is currently under active development and is **not** used or deployed in production. The security mitigations listed below are long-term targets for the future production release.

## Goal
Refine multi-factor and network-level access control over the core ecosystem dashboard.

## Open Mitigations

- [ ] **M4.1: Network Isolation**: Restrict the contextunity.view dashboard behind an internal Nginx proxy requiring VPN access (allow-list IP masking).
- [ ] **M4.2: Short-Lived Admin Tokens**: Introduce an `expires_at` field to `ContextToken` and mandate a maximum TTL of 15 minutes for any token assuming the `SuperAdmin` role.
- [ ] **M4.3: Multi-Factor Authentication**: Enforce MFA for all actions accessing the contextunity.view dashboard.
