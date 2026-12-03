---
id: F-002
title: "Forge Web Surface Hardening: Safe Redirects, CSRF and CSP, and One Serving-Posture Guard"
doc_type: contract
status: planned
services:
  - forge
release: "0.6"
owners:
  - services/forge/src/contextunity/forge/auth/
  - services/forge/src/contextunity/forge/app.py
  - services/forge/src/contextunity/forge/__main__.py
  - services/forge/src/contextunity/forge/config.py
depends_on: []
invariants:
  - "INV-FORGE-SAFE-REDIRECT: Post-login redirects accept only same-origin relative paths after normalization; backslash, encoded-slash, control-character, and scheme-bearing targets fall back to the dashboard root."
  - "INV-FORGE-STATE-CHANGE-PROTECTED: Every state-changing Forge request, including logout, is a non-GET request carrying a valid CSRF token, and every HTML response carries a restrictive Content-Security-Policy."
  - "INV-FORGE-SINGLE-POSTURE-GUARD: Forge resolves host, TLS, and https_only from one config source at application construction, so every launch path (CLI entry point or uvicorn app:app) runs the same non-loopback TLS guard."
---

# Forge Web Surface Hardening

## Outcome and Purpose

Close the non-critical Forge web findings from the 2026-12-03 audit (`F1`–`F3`)
in `0.6`. [F-001](F-001-forge-posture-legacy-cleanup-and-lineage-views.md)
(`0.8`) decommissions legacy stores and adds views on top of this hardened
surface. The Ansible `FORGE_SESSION_SECRET` provisioning gap (audit `I1`) is
owned by [P-302](archive/P-302-deployment-infrastructure-hardening.md).

Authority: [forge service](../architecture/forge-service.md),
[security model](../architecture/security-model.md).

---

## Tasks in this milestone

### task: forge-auth-redirect-csrf-and-csp

```yaml
task_ref: forge-auth-redirect-csrf-and-csp
target: "Normalize and restrict login redirects, add CSRF tokens to every state-changing form and endpoint, move logout to POST, and emit a restrictive CSP"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/forge/src/contextunity/forge/auth/
  - services/forge/src/contextunity/forge/app.py
  - services/forge/tests/test_forge_auth_login.py
status: planned
invariants:
  - "INV-FORGE-SAFE-REDIRECT"
  - "INV-FORGE-STATE-CHANGE-PROTECTED"
acceptance_criteria:
  - "F1 (auth/login.py:28-34): GIVEN next=/%5Cevil.example, next with a tab or other control character, or an absolute URL WHEN login completes THEN Forge redirects to the dashboard root."
  - "F3 (no CSRF tokens, logout via GET, no CSP): GIVEN a cross-site form post or a GET to logout WHEN received THEN Forge rejects it; HTML responses carry a Content-Security-Policy without unsafe-inline scripts."
```

### task: forge-serving-posture-and-tls-guard

```yaml
task_ref: forge-serving-posture-and-tls-guard
target: "Resolve host and TLS posture from one config source at app construction and enforce the non-loopback TLS guard for every launch path"
contract_revision: 1
depends_on:
  - forge-auth-redirect-csrf-and-csp
tags: [default]
scope:
  - services/forge/src/contextunity/forge/__main__.py
  - services/forge/src/contextunity/forge/config.py
  - services/forge/src/contextunity/forge/app.py
  - services/forge/tests/test_app.py
status: planned
invariants:
  - "INV-FORGE-SINGLE-POSTURE-GUARD"
acceptance_criteria:
  - "F2 (__main__.py vs config.py: no TLS, host source mismatch for https_only, guard bypassable via uvicorn app:app): GIVEN a non-loopback host without TLS outside explicit local dev WHEN Forge starts through the CLI entry point or through uvicorn app:app THEN both fail closed, and https_only follows the same resolved host."
```
