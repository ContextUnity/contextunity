---
id: F-002
title: 'Forge Web Surface Hardening: Safe Redirects, CSRF and CSP, and One Serving-Posture Guard'
doc_type: contract
status: completed
services:
- forge
release: '0.6'
owners:
- services/forge/src/contextunity/forge/auth/
- services/forge/src/contextunity/forge/app.py
- services/forge/src/contextunity/forge/__main__.py
- services/forge/src/contextunity/forge/config.py
depends_on: []
invariants:
- 'INV-FORGE-SAFE-REDIRECT: Post-login redirects accept only same-origin relative paths after normalization; backslash, encoded-slash, control-character, and scheme-bearing targets fall back to the dashboard root.'
- 'INV-FORGE-STATE-CHANGE-PROTECTED: Every state-changing Forge request, including logout, is a non-GET request carrying a valid CSRF token, and every HTML response carries a restrictive Content-Security-Policy.'
- 'INV-FORGE-SINGLE-POSTURE-GUARD: Forge resolves host, TLS, and https_only from one config source at application construction, so every launch path (CLI entry point or uvicorn app:app) runs the same non-loopback TLS guard.'
closure:
  status: completed
  closed_at: 2026-12-03T21:00:22.228Z
  target_base: main
  target_base_commit: 860e87dac74e569a650f7007c998b9d85b819eb8
  task_receipts:
    forge-auth-redirect-csrf-and-csp:
      run_id: F-002-20261203093403-1931271-1
      node_cursor: root:forge-auth-redirect-csrf-and-csp.deliver
      gate_id: deliver
      worker_id: f002-codex-deliver-auth
      claim_revision: 1
      contract_revision: 15
      candidate_tree: bd6c115c9c9d2adf48e244f148e6c434a343767b
      committed_oid: 46cc8c86c154fa6ba4bec89f0c4d0ccb4c60cbd7
      accepted_at: 2026-12-03T15:42:11.026Z
      rollup:
        verified_invariants:
          applicable:
          - INV-FORGE-SAFE-REDIRECT
          - INV-FORGE-STATE-CHANGE-PROTECTED
          verified: []
    forge-serving-posture-and-tls-guard:
      run_id: F-002-20261203093403-1931271-1
      node_cursor: root:forge-serving-posture-and-tls-guard.deliver
      gate_id: deliver
      worker_id: f002-codex-deliver-posture
      claim_revision: 1
      contract_revision: 7
      candidate_tree: ba9d776ded9162f53fe809a9bbedee3a76865287
      committed_oid: b580372afe1145597ada27e678b6e35020dd9978
      accepted_at: 2026-12-03T15:55:07.185Z
      rollup:
        verified_invariants:
          applicable:
          - INV-FORGE-SINGLE-POSTURE-GUARD
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-FORGE-SAFE-REDIRECT
      - INV-FORGE-STATE-CHANGE-PROTECTED
      - INV-FORGE-SINGLE-POSTURE-GUARD
      verified: []
    decisions:
    - 'F-002 blueprint decisions. (D1) One web-security owner: new auth/ module with a Forge web-security middleware ordered SessionMiddleware -> web-security -> ForgeAuthMiddleware; it owns CSRF enforcement for ALL unsafe methods on ALL paths (incl. public /login/ and /logout/, no bearer exemption), per-request CSP nonce, and CSP + nosniff/referrer headers on text/html responses. (D2) CSRF = session-bound synchronizer token in the signed Starlette session, rotated on login success and cleared on logout, compared constant-time against X-CSRFToken header (existing GridView JS contract: reads csrftoken cookie -> X-CSRFToken) or csrf_token form field; mirrored into a non-HttpOnly SameSite=Strict csrftoken cookie whose Secure flag uses the same https_only value app.py passes to SessionMiddleware. Logout becomes POST-only. (D3) CSP: script-src ''self'' ''nonce-*'' plus exact pinned CDN script URLs already used (htmx@1.9.10, echarts@5.4.3); no unsafe-inline/unsafe-eval for scripts; style-src keeps ''unsafe-inline'' (AC only restricts scripts) plus Google Fonts; object-src none, base-uri none, frame-ancestors none, form-action self. Inline <script> blocks get the nonce via one accessor installed in _install_dashboard_filters (both Jinja envs) and grid_js_tags; the 17 inline on*= handlers in dashboard templates become delegated listeners (nonces do not cover attributes). (D4) Safe redirect: _safe_next_path validates the fully percent-decoded target (reject backslash, ASCII control/whitespace, scheme, authority, leading //) -> ''/''; ForgeAuthMiddleware._login_redirect encodes next as one query component so producer/consumer agree on a single decode. (D5) Serving posture: ForgeConfig gains http_host (FORGE_HTTP_HOST, default 127.0.0.1) and a closed StrEnum TLS mode {off, native, proxy, local-dev-plaintext} (+ cert/key paths for native); one resolver in config.py replaces validate_http_runtime_security, returns a frozen posture (host, https_only, ssl files) and fails closed for non-loopback+off, native without readable cert/key, non-loopback without FORGE_SESSION_SECRET, non-loopback with CU_FORGE_BOOTSTRAP_BEARER. app.py builds the app through a factory that calls the resolver at construction (so uvicorn app:app fails closed) and feeds https_only to SessionMiddleware and the CSRF cookie; __main__ binds uvicorn from the same posture. cfg.host (generic gRPC bind base field) stops driving https_only; Redis registry advertisement unchanged. (D6) Scope extensions needed (inside services/forge + docs): task1 -> dashboard/templates/**, dashboard/assets.py, dashboard/render.py, dashboard/jinja_env.py, tests/dashboard/test_dashboard_routes.py (+ any dashboard test that POSTs), docs/architecture/forge-service.md, docs/reference/operator-auth.md; task2 -> tests/test_forge_auth_login.py (existing validate_http_runtime_security tests), docker-compose.yml (forge env declares local-dev-plaintext), docs/environment.md, docs/reference/operator-auth.md, docs/architecture/forge-service.md. (D7) Deferred to P-302 provisioned-secrets-and-credentials: Ansible forge.env.j2 binds 0.0.0.0 with no HTTP TLS and will now fail closed until it provisions native TLS (existing certs/forge.crt/key) or declares proxy. Residual: an operator-supplied ''uvicorn --host'' that disagrees with FORGE_HTTP_HOST is not detectable at construction; documented, not guarded.'
    - 'Blockers #48, #49 and #57 are resolved. The operator switched independent_reviewer gates from Gemini Neon (out of quota) to Codex CLI. The Codex workers run their shell commands through lean-ctx ctx_shell, which is allowed. Both tasks were then reviewed and delivered by Codex: forge-auth-redirect-csrf-and-csp at 46cc8c86, and forge-serving-posture-and-tls-guard at b580372a.'
    deferred_findings:
    - 'Owner P-302 (provisioned-secrets-and-credentials / least-privilege-images-and-ansible-posture): after F-002 forge-serving-posture-and-tls-guard, Ansible forge.env.j2 (FORGE_HTTP_HOST=0.0.0.0, no HTTP TLS) and services/forge/Dockerfile (ENV FORGE_HTTP_HOST=0.0.0.0) fail closed unless the deployment sets the Forge HTTP TLS mode to native (reuse certs/forge.crt + forge.key) or proxy. F-002 only updates the dev docker-compose.yml forge env to local-dev-plaintext.'
    - 'Owner P-302 (addendum to #24): infrastructure/scripts/start_contextunity_services.sh start_forge exports FORGE_HTTP_HOST=${FORGE_HTTP_HOST:-0.0.0.0} and launches python -m contextunity.forge; after F-002 forge-serving-posture-and-tls-guard it fails closed unless it binds 127.0.0.1 or declares the Forge HTTP TLS mode. Also infrastructure/ansible/README.md:143 describes the Forge bind posture and should be reconciled with the new TLS modes.'
  metrics_summary:
    decisions_count: 2
    deferred_findings_count: 2
    failed_traces: 5
    passed_traces: 19
    task_receipts_count: 2
    tasks_cancelled: 0
    tasks_completed: 2
    tasks_total: 2
    total_claims: 19
    total_review_cycles: 2
    total_traces: 26
---

# Forge Web Surface Hardening

## Outcome and Purpose

Close the non-critical Forge web findings from the 2026-12-03 audit (`F1`–`F3`)
in `0.6`. [F-001](../F-001-forge-posture-legacy-cleanup-and-lineage-views.md)
(`0.8`) decommissions legacy stores and adds views on top of this hardened
surface. The Ansible `FORGE_SESSION_SECRET` provisioning gap (audit `I1`) is
owned by [P-302](../../platform/archive/P-302-deployment-infrastructure-hardening.md).

Authority: [forge service](../../../architecture/forge-service.md),
[security model](../../../architecture/security-model.md).

---

## Tasks in this milestone

### task: forge-auth-redirect-csrf-and-csp

```yaml
task_ref: forge-auth-redirect-csrf-and-csp
target: Normalize and restrict login redirects, add CSRF tokens to every state-changing form and endpoint, move logout to POST, and emit a restrictive CSP
scope:
- services/forge/src/contextunity/forge/auth/
- services/forge/src/contextunity/forge/app.py
- services/forge/tests/test_forge_auth_login.py
extended_scope:
- path: services/forge/src/contextunity/forge/dashboard/templates/**
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: services/forge/src/contextunity/forge/dashboard/assets.py
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: services/forge/src/contextunity/forge/dashboard/render.py
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: services/forge/src/contextunity/forge/dashboard/jinja_env.py
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: services/forge/tests/dashboard/test_dashboard_routes.py
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: services/forge/tests/dashboard/test_dashboard_grid_prefs.py
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: services/forge/tests/dashboard/test_dashboard_canonical_admin_storage.py
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: services/forge/tests/dashboard/test_trace_view.py
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: services/forge/tests/test_hierarchy.py
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: services/forge/tests/dashboard/test_dashboard_grid_render_host.py
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: docs/architecture/forge-service.md
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: docs/reference/operator-auth.md
  reason: 'F-002 blueprint D6/N1/N4: CSRF+CSP nonce wiring through dashboard rendering and tests that POST or render templates'
- path: services/forge/tests/support/forge_csrf.py
  reason: Shared test helper obtaining the session CSRF token from GET /login/ for the 4 test modules that POST (avoid clones)
tags:
- default
invariants:
- INV-FORGE-SAFE-REDIRECT
- INV-FORGE-STATE-CHANGE-PROTECTED
acceptance_criteria:
- 'F1 (auth/login.py:28-34): GIVEN next=/%5Cevil.example, next with a tab or other control character, or an absolute URL WHEN login completes THEN Forge redirects to the dashboard root.'
- 'F3 (no CSRF tokens, logout via GET, no CSP): GIVEN a cross-site form post or a GET to logout WHEN received THEN Forge rejects it; HTML responses carry a Content-Security-Policy without unsafe-inline scripts.'
contract_revision: 1
status: completed
receipt:
  run_id: F-002-20261203093403-1931271-1
  node_cursor: root:forge-auth-redirect-csrf-and-csp.deliver
  gate_id: deliver
  worker_id: f002-codex-deliver-auth
  claim_revision: 1
  contract_revision: 15
  candidate_tree: bd6c115c9c9d2adf48e244f148e6c434a343767b
  committed_oid: 46cc8c86c154fa6ba4bec89f0c4d0ccb4c60cbd7
  accepted_at: 2026-12-03T15:42:11.026Z
  rollup:
    verified_invariants:
      applicable:
      - INV-FORGE-SAFE-REDIRECT
      - INV-FORGE-STATE-CHANGE-PROTECTED
      verified: []
```

### task: forge-serving-posture-and-tls-guard

```yaml
task_ref: forge-serving-posture-and-tls-guard
target: Resolve host and TLS posture from one config source at app construction and enforce the non-loopback TLS guard for every launch path
scope:
- services/forge/src/contextunity/forge/__main__.py
- services/forge/src/contextunity/forge/config.py
- services/forge/src/contextunity/forge/app.py
- services/forge/tests/test_app.py
extended_scope:
- path: services/forge/tests/test_forge_auth_login.py
  reason: 'Blueprint D5/D6: migrate validate_http_runtime_security tests and document/declare Forge HTTP TLS posture'
- path: docker-compose.yml
  reason: 'Blueprint D5/D6: migrate validate_http_runtime_security tests and document/declare Forge HTTP TLS posture'
- path: docs/environment.md
  reason: 'Blueprint D5/D6: migrate validate_http_runtime_security tests and document/declare Forge HTTP TLS posture'
- path: docs/reference/operator-auth.md
  reason: 'Blueprint D5/D6: migrate validate_http_runtime_security tests and document/declare Forge HTTP TLS posture'
- path: docs/architecture/forge-service.md
  reason: 'Blueprint D5/D6: migrate validate_http_runtime_security tests and document/declare Forge HTTP TLS posture'
depends_on:
- forge-auth-redirect-csrf-and-csp
tags:
- default
invariants:
- INV-FORGE-SINGLE-POSTURE-GUARD
acceptance_criteria:
- 'F2 (__main__.py vs config.py: no TLS, host source mismatch for https_only, guard bypassable via uvicorn app:app): GIVEN a non-loopback host without TLS outside explicit local dev WHEN Forge starts through the CLI entry point or through uvicorn app:app THEN both fail closed, and https_only follows the same resolved host.'
contract_revision: 1
status: completed
receipt:
  run_id: F-002-20261203093403-1931271-1
  node_cursor: root:forge-serving-posture-and-tls-guard.deliver
  gate_id: deliver
  worker_id: f002-codex-deliver-posture
  claim_revision: 1
  contract_revision: 7
  candidate_tree: ba9d776ded9162f53fe809a9bbedee3a76865287
  committed_oid: b580372afe1145597ada27e678b6e35020dd9978
  accepted_at: 2026-12-03T15:55:07.185Z
  rollup:
    verified_invariants:
      applicable:
      - INV-FORGE-SINGLE-POSTURE-GUARD
      verified: []
```
