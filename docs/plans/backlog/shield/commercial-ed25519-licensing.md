---
id: BKL-SHIELD-001
title: "Commercial Ed25519 cryptographic licensing for closed-source deployments"
doc_type: backlog
status: planned
services:
  - shield
  - core
kind: deferred
priority: low
problem: "Future B2B commercial deployments need cryptographic license verification (seats, expiration, feature tier) bound to Shield's Ed25519 signing authority."
trigger: "Promote when preparing commercial B2B packaging after Shield Ed25519 production authority and selective AOT boundary are delivered."
depends_on:
  - S-002
owners:
  - services/shield/src/contextunity/shield/signing/
---

# Commercial Ed25519 cryptographic licensing for closed-source deployments

## Distilled idea

- Signed license payload (`tenant_limit`, `feature_tier`, `expires_at`, `deployment_id`) signed offline with vendor Ed25519 private key and verified at startup/refresh against a pinned public key inside Shield.
- Explicit offline grace window and clear fail-closed behavior on tampered/expired commercial licenses without weakening OSS/local open-source modes.
- Replaces the obsolete Feb 2026 draft (which referenced deleted `ContextZero` and `ContextWorkshop` services); AOT compilation for closed-source Shield modules is tracked separately under Shield hardening.
