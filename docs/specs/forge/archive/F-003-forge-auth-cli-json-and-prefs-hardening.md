---
id: F-003
title: Forge Auth Revocation, Raw CLI JSON Output, Prefs Rollback, and Honest Charts
spec: contract
doc_type: contract
status: completed
services:
- forge
release: '0.6'
depends_on: []
guidance:
  hitl: pro
owners:
- services/forge/src/contextunity/forge/__main__.py
- services/forge/src/contextunity/forge/auth/
- services/forge/src/contextunity/forge/cli/
- services/forge/src/contextunity/forge/dashboard/context_types.py
- services/forge/src/contextunity/forge/dashboard/host.py
- services/forge/src/contextunity/forge/dashboard/render.py
- services/forge/src/contextunity/forge/dashboard/pages/builders.py
- services/forge/src/contextunity/forge/dashboard/routes.py
- services/forge/src/contextunity/forge/dashboard/templates/base.html
- services/forge/src/contextunity/forge/dashboard/templates/dashboard/grid_templates/agent_hierarchy_body.html
- services/forge/tests/test_forge_auth_login.py
- services/forge/tests/test_forge_auth_hardening.py
- services/forge/tests/conftest.py
- services/forge/tests/test_forge_cli_json.py
- services/forge/tests/test_service_health_status.py
- services/forge/tests/dashboard/test_dashboard_grid_prefs.py
- services/forge/tests/dashboard/test_dashboard_routes.py
- services/forge/tests/dashboard/test_prefs_and_charts_honesty.py
invariants:
- 'INV-FORGE-SINGLE-ASYNC-AUTH-VERIFIER: Every Forge HTTP authentication path routes through one async verifier that checks Redis revocation (is_token_revoked), project binding, and the exact matched token string without sync non-revocation shortcuts.'
- 'INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT: Forge CLI --json output emits raw unformatted JSON bytes without Rich markup or line folding, dashboard charts never fabricate zero failed/running series from unclassified totals, and third-party CDN assets carry SRI or are served locally.'
- 'INV-FORGE-PREFS-TRANSACTION-ISOLATION: Failed SQLite preference commits roll back before releasing the connection lock so a failed write can never be committed by a subsequent save.'
acceptance_criteria:
- 'AC-1: GIVEN a revoked Forge operator/session token or substituted X-Context-Token header WHEN presented to any Forge HTTP route THEN the single async verifier rejects it with 401 and AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER drops to 0 hits (AUD-002 U2-008).'
- 'AC-2: GIVEN any of the 6 Forge CLI commands invoked with --json on payloads containing Rich markup tokens ([bold]x[/bold]) and strings wider than console width WHEN stdout is parsed with json.loads THEN parsing succeeds losslessly with exact bytes and AUDIT-CLI-NO-RICH-CONSOLE-PRINT-JSON-DUMPS drops to 0 hits (AUD-002 U2-077).'
- 'AC-3: GIVEN a failed SqlitePrefs.save() commit (SQLITE_BUSY) followed by a second save on the shared connection WHEN the database is reopened THEN the failed write is rolled back and absent while only the second save is persisted (AUD-002 U2-050).'
- 'AC-4: GIVEN /api/chart-data/ with unclassified trace buckets and dashboard templates WHEN rendered THEN ChartDataPayload and /api/chart-data/ expose honest measured series without fabricated failed=0/running=0 appends (0 hits on AUDIT-FORGE-CHART-NO-HARDCODED-ZERO-OUTCOMES; addresses the Forge side of cross-package AUD-002 U2-076) and dashboard templates pin SRI/local assets without unpinned third-party scripts (AUD-002 U2-014).'
required_skills:
- acdd
- contract-planning
- test-suite-rules
- code-quality
closure:
  status: completed
  closed_at: 2027-01-02T07:06:09.978Z
  target_base: main
  target_base_commit: df43376712960b418eb5bbd438e146f443a62a02
  task_receipts:
    forge-cli-raw-json-output:
      run_id: F-003-20270101223053-3510643-1
      node_cursor: root:forge-cli-raw-json-output.deliver
      gate_id: deliver
      worker_id: f003-cli-deliver-1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 013d0899f242e0d00818ccae40f8122cd7774207
      committed_oid: fcd7d3c5f856f9819633ad9be37b66f5432302ca
      accepted_at: 2027-01-01T23:43:11.600Z
      rollup:
        verified_invariants:
          applicable:
          - INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT
          verified: []
        review_summary: Deliver forge-cli-raw-json-output
    forge-http-auth-revocation-and-sri:
      run_id: F-003-20270101223053-3510643-1
      node_cursor: root:forge-http-auth-revocation-and-sri.deliver
      gate_id: deliver
      worker_id: f003-auth-deliver-1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 0f09651010eb3081a31769be18116921e7ecb67d
      committed_oid: afa8956888d618c206f5b9b37f9dd21abd9745d2
      accepted_at: 2027-01-02T00:23:58.000Z
      rollup:
        verified_invariants:
          applicable:
          - INV-FORGE-SINGLE-ASYNC-AUTH-VERIFIER
          - INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT
          verified: []
    forge-prefs-rollback-and-honest-charts:
      run_id: F-003-20270101223053-3510643-1
      node_cursor: root:forge-prefs-rollback-and-honest-charts.deliver
      gate_id: deliver
      worker_id: f003-prefs-deliver-1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: bd70db3a00da2c9c7603064b11084b7b2948b40f
      committed_oid: c4fbccf135bcdb07969dcc5efbbe65667a569773
      accepted_at: 2027-01-02T01:49:11.620Z
      rollup:
        verified_invariants:
          applicable:
          - INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT
          - INV-FORGE-PREFS-TRANSACTION-ISOLATION
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-FORGE-SINGLE-ASYNC-AUTH-VERIFIER
      - INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT
      - INV-FORGE-PREFS-TRANSACTION-ISOLATION
      verified: []
    decisions:
    - |-
      F-003 Blueprint Architectural Decisions (ADR-0014, ADR-0017, ADR-0025):

      1. Single Async Forge Auth Verifier (Task 1, U2-008 / AC-1):
         - Consolidate all Forge HTTP/session token verification into one async verifier in services/forge/src/contextunity/forge/auth/operator_bearer.py backed by Core build_verifier_backend(..., allow_local_platform_hmac=True), backend.verify + contextunity.core.parsing.json_loads + token_from_payload_dict, resolve_verified_project_binding, and await is_token_revoked (zero calls to sync extract_and_verify_token_from_http_request or verify_token_string -> 0 hits on AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER).
         - Remove dead sync shims verify_grpc_token (middleware.py:166) and resolve_operator_context_token (operator_bearer.py:78) proven zero-caller by prove_removal.
         - Extract the exact matched token from Authorization Bearer OR X-Context-Token (fail closed with 401 on conflicting dual headers or blank/malformed tokens; never fall back to request.session["context_token"]), bind that exact string into request ContextVar, and enforce an HTTP-request-active guard so resolve_operator_bearer_string() NEVER substitutes CU_FORGE_BOOTSTRAP_BEARER inside HTTP requests (preserving bootstrap fallback strictly for CLI and lifespan startup).
         - Enforce fail-closed unsafe-method write gating in ForgeAuthMiddleware: non-safe HTTP methods (POST/PUT/PATCH/DELETE) require Permissions.ADMIN_WRITE except the explicit subject-scoped UI preference path /grid/preferences/ (which preserves test_dashboard_grid_prefs.py ADMIN_READ contract) while still honoring explicit write_paths overrides.

      2. Third-Party Script SRI Pinning (Task 1, U2-014 / AC-4):
         - Keep CDN delivery with exact verified sha384 SRI + crossorigin="anonymous" (vendoring static assets is outside F-003 owners and would break out-of-scope test_dashboard_grid_render_host.py:118 external-echarts assertion).
         - Own one canonical pinned external script catalog (URL -> sha384 digest) in auth/web_security.py; derive CSP script-src and render.py GridViewHostConfig.echarts_cdn_url from it; pin SRI attributes on base.html, agent_hierarchy_body.html, and render_dashboard_page HTML output (covering grid_view_spec assets/js.html script tags).

      3. Raw Stdout CLI JSON Output (Task 2, U2-077 / AC-2):
         - Add one leaf helper in services/forge/src/contextunity/forge/cli/_output.py using contextunity.core.parsing.json_dumps(payload, indent=2, default=str) + raw sys.stdout.write + flush (no Rich Console markup or wrapping).
         - Route all 7 console.print(json.dumps(...)) sites across all 6 CLI modules (8 Typer commands) through this helper (0 hits on AUDIT-CLI-NO-RICH-CONSOLE-PRINT-JSON-DUMPS) and replace relative package import in cli/app.py to clear the cli/__init__.py <-> cli/app.py SCC cycle.

      4. SQLite Prefs Rollback & Honest Chart Series (Task 3, U2-050 / AC-3, Forge side of U2-076 / AC-4):
         - In dashboard/host.py SqlitePrefs.save() and _init_schema(), wrap execute + commit inside self._lock with explicit try/except BaseException rollback when self._conn.in_transaction before re-raising (Python sqlite3 with-block does NOT roll back when commit() itself raises SQLITE_BUSY). Expose optional busy timeout parameter for deterministic zero-sleep two-connection SQLITE_BUSY proof, and burn down the 2 touched AUDIT-PARSING-JSON-LOADS-SINGLE-OWNER hits in host.py via contextunity.core.parsing.json_loads.
         - Redefine ChartDataPayload in dashboard/context_types.py to strictly measured series (labels: list[str], total: list[int]), update chart_data_payload in dashboard/pages/builders.py to emit only measured counts (0 hits on AUDIT-FORGE-CHART-NO-HARDCODED-ZERO-OUTCOMES), and update test_dashboard_routes.py assertion.

      5. AUD-002 Audit Adoption & Triage:
         - Adopted active F-003 findings (4): U2-008, U2-014 (Task 1), U2-077 (Task 2), U2-050 (Task 3). Partial Forge-side closure: U2-076 (Task 3; stays planned in AUD-002 pending Brain status-grouped aggregates).
         - Intersecting unassigned planned findings kept in backlog (7): U2-002 (Shield-primary SQLite perms), U2-068 (Brain v1 cost_micros), U2-074 (Brain analytics security_flags/hour buckets), U2-081 (Brain/Core trace truncation), U2-082 (repo-wide json.loads; 2 host.py hits burned down opportunistically in Task 3), U2-093 (Brain timing parity), U2-100 (Core/Forge pyproject httpx packaging). Active finding owned by another spec left untouched: U2-107 (owner_spec: P-304, auth/login.py:19).

      6. @coordinator Scope Advisory for Wave 0 Task 1:
         - services/forge/tests/dashboard/test_dashboard_grid_prefs.py:18,120 is the sole test caller of sync resolve_context_token_from_bearer, and build_check runs basedpyright across all of services/forge (including tests). Because test_dashboard_grid_prefs.py is in F-003 owners and Task 3 depends_on Task 1 (sequential Wave 0 -> Wave 1, identical to render.py), admit test_dashboard_grid_prefs.py into Task 1 scope (via F-003 sync or extend-scope) before Task 1 build so Task 1 cleanly eliminates the sync function with zero basedpyright regression.
    - |-
      @coordinator @f003-auth-builder-1 Supervisor ruling on finding #345 (re: decision #328, task forge-http-auth-revocation-and-sri):

      1. services/forge/tests/conftest.py admission — APPROVED (via F-003 spec sync):
      - Verified live `pytest services/forge/tests`: 46 failed, 42 errors across 5 files (in-scope test_forge_auth_login.py [41] and dashboard/test_dashboard_grid_prefs.py [1]; out-of-scope dashboard/test_dashboard_grid_render_host.py [3], dashboard/test_dashboard_canonical_admin_storage.py [1], and Task 3 dashboard/test_dashboard_routes.py [42 errors]). Root cause: RedisConfig defaults to enabled=True (redis://localhost:6379/0) and TokenBuilder.mint_root() assigns revocation_id, so Core is_token_revoked fails closed (Errno 111 -> 401).
      - No in-scope alternative is acceptable: weakening production fail-closed revocation violates F-003 AC-1 / INV-FORGE-SINGLE-ASYNC-AUTH-VERIFIER, and admitting 3 extra test files to disable Redis across 7 ForgeConfig sites skips the revocation path and widens scope unnecessarily.
      - Overlap check passed: no active run (P-310, B-001, S-003, F-003 Tasks 2/3) and no active/planned spec reserves services/forge/tests/conftest.py (only Wave 20 blocked P-304 has broad services/).
      - Coordinator action: add services/forge/tests/conftest.py to F-003 owners and Task 1 scope via spec sync.
      - Mandatory fixture contract (must NOT hide fail-closed revocation): add one minimal function-scoped autouse fixture yielding a fresh FakeServer (e.g. forge_revocation_redis) that patches ONLY redis.asyncio.from_url; return FakeRedis(server=server, decode_responses=True) ONLY for the default localhost test URL (url.startswith("redis://localhost:6379")) and raise ConnectionError for any other URL so non-default unreachable URLs stay offline and fail closed. Never patch is_token_revoked, resolve_context_token_from_bearer, or ForgeConfig.redis. Reuse this fixture in test_forge_auth_hardening.py and keep explicit fail-closed proofs (server.connected = False, non-local redis.enabled = False, and non-default URL or overridden from_url failure).

      2. Budget / max_net_loc — APPROVED AT 410 (see machine-readable JSON approval decision):
      - Tracked diff (+61 net LOC across 9 files: 58 prod + 3 in test_dashboard_grid_prefs.py) has zero unneeded surface; all changes map 1:1 to F-003 AC-1/AC-4 and decision #328.
      - Required test trims in services/forge/tests/test_forge_auth_hardening.py (currently 346 LOC) before submitting:
        (a) remove its duplicate FakeServer/from_url patch and FakeRedis import by consuming the conftest.py fixture (~-9 LOC);
        (b) remove test_legacy_unbound_project_token_takes_the_binding_of_its_key_owner plus its asyncio and resolve_context_token_from_bearer imports (not in F-003 contract; couples to deprecated LEGACY_PROJECT_BINDING_MIGRATION_ENABLED slated for removal in P-003 K2, ~-10 LOC);
        (c) prune redundant duplicate matrix rows hitting identical branches or already covered in test_forge_auth_login.py (empty [], extra dual-header/non-Bearer variants, exp_unix=1.0, duplicate shield=True revocation/binding rows, ~-8 LOC).
      - Reinvest ~6-10 LOC for _session_verifiers teardown cleanup and fail-closed non-default URL / session["context_token"] checks. Expected total: ~61 tracked + ~14 conftest.py + ~325-330 hardening tests = ~400-405 net LOC <= 410.

      3. Process-wide session public-key cache (_session_verifiers) without refetch-on-failure — ACCEPTABLE in this build (do NOT add refetch-on-failure in Forge):
      - Normal key rotation (ShieldDBPKIMixin.rotate_key) increments kid (<project>:session-v{n+1}), so rotated keys miss the cache and fetch fresh keys; revocation and project-epoch checks run on every request via is_token_revoked.
      - A stale cached (shield_url, kid) entry occurs only on Shield DB wipe or project delete+recreate reusing session-v1 and fails strictly closed (401).
      - Copying ServicePermissionInterceptor._retry_with_fresh_key into Forge would clone an unauthenticated Shield-RPC amplification defect explicitly owned by Core P-003 (K1 TTL expiry on _session_verifiers, K8 negative-cache throttling on interceptors.py:206 + backend_resolver, K12 single verifier resolver owner, plus AUD-002 U2-005) while packages/core/** is outside F-003 scope.
      - Test hygiene fix required in this build: isolate/clean _session_verifiers on session_signer teardown in test_forge_auth_hardening.py (matching packages/core/tests/test_security.py) so cached test verifiers do not leak across tests.
    - '{"approved_max_net_loc":410,"reason":"Admitting services/forge/tests/conftest.py (+~14 LOC) for URL-guarded autouse fakeredis transport alongside zero-bloat +61 LOC tracked auth/SRI diff and trimmed test_forge_auth_hardening.py (~325-330 LOC after removing duplicate FakeServer setup, out-of-contract legacy unbound token test, and duplicate matrix rows) warrants 410 net LOC."}'
    - '{"approved_max_net_loc":270,"reason":"Engine-measured net LOC is 25 of 240; counting the new test file it is 263. The growth closes impl_review finding 358 with exact-bytes and populated recurring rows, production code unchanged."}'
    - '{"approved_max_net_loc":470,"reason":"impl_review finding 363 requires header validation before session success plus post-await expiry and session liveness checks with tests; candidate was already at the approved 410. Ceiling only, minimal fix expected."}'
    - |-
      Rearchitect Decision for task `forge-cli-raw-json-output` (F-003 AC-2 / U2-077 / INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT; closes review clinic #358 -> #366):

      1. Root-Cause Diagnosis:
      - Production code is sound and complete (zero production edits needed): `cli/_output.py:emit_json` is the single Core `json_dumps(indent=2, default=str)` + trailing LF raw-stdout owner across all 7 call sites in all 6 modules (0 hits on `AUDIT-CLI-NO-RICH-CONSOLE-PRINT-JSON-DUMPS`, 0 CLI import cycles, +25 net prod LOC).
      - Both review rejections (#358 and #366) originated in an incomplete test contract in `services/forge/tests/test_forge_cli_json.py`: `_Scenario.human` accepted only a single string (causing rework #1 to replace `debug-case`'s table check with the footer check), and several contracted output paths remained unrepresented (multi-output human tables/footers on `traces` and `status`, blueprint empty-tenants scenario, conditional-output suppression arms, populated human row rendering, and forced-color ANSI immunity on `--json`).

      2. Complete Contracted CLI Output Behavior Set (Authoritative Verification Matrix for `build` and `impl_review`):
      Keep ONE parametrized Typer `CliRunner` contract matrix in `services/forge/tests/test_forge_cli_json.py` (alongside unchanged `services/forge/tests/test_service_health_status.py`).

      (a) Universal Machine (`--json`) Contract (every row, invoked with narrow width + forced color: `COLUMNS=40`, `FORCE_COLOR=1`, `TERM=xterm-256color`, `NO_COLOR=""`, and `CliRunner.invoke(..., color=True)`):
      - Exit code 0.
      - Exact lossless `json_loads(stdout) == expected_payload` preserving Rich markup substrings (`[bold]x[/bold]`, `[red]fail[/red]`, `[link=...]click[/link]`, `\[brackets]`), unicode, quotes/backslashes/newlines, and strings >120 and >240 chars without folding.
      - Exact wire-byte equality `stdout == json_dumps(expected_payload, indent=2) + "\n"` (proving trailing LF, `indent=2`, deterministic ASCII escaping, zero ANSI escape sequences, and early return before any human output).
      - Non-JSON scalar serialization (`UUID`, `datetime`, `Path`) via `default=str` proven in `status` (plus typed models in `debug-case*` and `fault-spool-*`).

      (b) Universal Human (non-`--json`) Contract (every row, invoked with narrow width `COLUMNS=40` without forced color):
      - Replace single `human: str` with structured multi-token expectations: `human_expected: tuple[str, ...]` (every token present) and `human_absent: tuple[str, ...] = ()` (no token present).
      - Every `console.print` / `console.print_json` statement across all 6 modules, every row-population path, and BOTH arms (`True` and `False`) of every conditional output (`status` `if tenants:`, `debug-case` `if trace_refs:`) must be proven so dropping any table, footer, row loop, or conditional guard fails the suite.

      (c) Complete 16-Row Matrix Across All 6 Modules / 8 Commands (no untested output path remains):
      1. `status` (populated tenants + UUID/datetime/Path analytics + long markup tenant filter): JSON exact envelope; human expects primary `Forge Status` (`ONLINE`), secondary `Tenants` table (`Trace count`), and populated tenant row content.
      2. `status-empty` (empty tenants `[]`, blueprint edge case #4): JSON exact envelope with `"tenants": []`; human expects `Forge Status` (`ONLINE`) and forbids `Trace count` (proves `if tenants:` False arm).
      3. `traces` (search, populated): JSON exact search envelope; human expects `Traces` table, populated row content, AND `Total: 1` footer (closes latent `traces.py:62` mirror of #366).
      4. `traces-empty` (search, empty `[]`, `total=0`): JSON exact empty envelope; human expects `Traces` table AND `Total: 0` footer and forbids populated row content.
      5. `traces-session` (`--session` populated): JSON exact session envelope (`traces`, `session_id`, `total`); human expects `Traces` table, populated row content, AND `Total: 1` footer.
      6. `memory` (populated stats + tenant): JSON exact `{"layer_stats", "tenant"}`; human expects `Memory Layer Stats` table AND populated key row.
      7. `fault-spool-status` (populated with 128-char markup+unicode `last_error_code`): JSON exact `model_dump(mode="json")`; human expects rendered status keys/values (`"enabled": true`, `"capacity_state": "available"`).
      8. `fault-spool-records` (populated): JSON exact `{"records": [...]}`; human expects `"records"` AND populated record field (`"delivery_kind": "occurrence"`).
      9. `fault-spool-records-empty` (empty `[]`): JSON exact `{"records": []}`; human expects `"records": []`.
      10. `conversations` (populated, with a short `role` field in the test row): JSON exact list; human expects `Conversation History` table AND rendered role cell.
      11. `conversations-empty` (empty `[]`): JSON exact `[]`; human expects `Conversation History` table and forbids the populated role token.
      12. `debug-cases` (non-recurring populated): JSON exact `{"cases": [...]}`; human expects `DebugCases` table AND rendered state cell (`open`).
      13. `debug-cases-recurring` (`--recurring` populated, #358): JSON exact `{"cases": [...]}`; human expects `DebugCases` table AND rendered state cell (`open`).
      14. `debug-cases-recurring-empty` (`--recurring` empty): JSON exact `{"cases": []}`; human expects `DebugCases` table and forbids `open`.
      15. `debug-case` (populated with occurrence `trace_id`, #366): JSON exact `DebugCaseDetail` dump; human expects `DebugCase` table, rendered state cell (`open`), `Trace refs:` footer, AND the trace UUID.
      16. `debug-case-no-traces` (`DebugCaseDetail` with `occurrences=()`): JSON exact dump; human expects `DebugCase` table and `open`, and forbids `Trace refs:` (proves `if trace_refs:` False arm).

      3. Explicit Boundaries & Budget Discipline:
      - Zero production code changes in `services/forge/src/contextunity/forge/cli/`.
      - Out-of-scope deferred items stay untouched: `services/forge/src/contextunity/forge/__main__.py` (`debug-cases` omission in `_CLI_SUBCOMMANDS`, #340) and `packages/cli/src/contextunity/cli/commands/forge.py` (deferred per U2-077).
      - Do not duplicate `ServiceHealthReader` serialization/cleanup/error-propagation proofs already owned by `services/forge/tests/test_service_health_status.py`, do not add standalone per-finding test functions, and do not monkeypatch private module `console` globals.
      - Stay strictly within the existing coordinator-approved `270` net LOC budget (#362) without requesting a budget increase (drop redundant default `None` kwargs on `DebugCaseOccurrenceView` and hoist repeated dumps/args cleanly; keep standard multi-line ruff formatting).
      - Builder self-mutation verification before submitting `build`: confirm removal of `console.print(table)` in `debug_case.py:88`, `traces.py:62`, and `status.py:65`, removal of `if tenants:`/`if trace_refs:` guards, removal of `+ "\n"` in `_output.py:16`, and `[] if recurring else cases` in `debug_case.py:45` all fail `test_forge_cli_json.py`, restoring via copy-aside + SHA-256 check.
    - |-
      Rearchitect Decision for task `forge-http-auth-revocation-and-sri` (F-003 AC-1 / AC-4 / U2-008 / U2-014 / `INV-FORGE-SINGLE-ASYNC-AUTH-VERIFIER` / `INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT`; closes #363 -> #367 -> #377 and settles #357/#367):

      1. Root-Cause Diagnosis & Production Audit:
      - Production code is sound, minimal, and complete (+63 net prod LOC across 8 tracked files; 0 hits on `AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER`, 0 lint errors, 0 auth dead tails/clones, 0 observed runtime bypasses in #377). **Zero production edits are needed.**
      - Why two review cycles occurred: neither #328 nor #363 settled the full header-vs-session precedence contract. Round 1 (#357) let a live browser session ignore headers; rework #1 (#367) correctly inverted precedence so any presented header is the sole credential, and fixed both #363 runtime defects (post-await expiry, post-await session liveness, `login_submit` `token_ttl <= 0`). However, `test_forge_auth_hardening.py` left four proof gaps across the credential/session state machine: (a) well-formed revoked headers paired with a live session (#377 F003-IMPL-3), (b) displaced no-session exact downstream-bearer forwarding (#377 F003-IMPL-4), plus latent untested branches: (c) valid-but-underprivileged header vs privileged live session (no 403->session fallback), (d) duplicate `Authorization` and conflicting dual headers, (e) revoked browser session HTML 302 redirect + cookie/store cleanup, and (f) `POST /login/` rejecting valid tokens lacking `ADMIN_READ` (`login.py:92`).

      2. Authoritative Credential & Session Behavior Contract (Complete Verification Set for `build` and `impl_review`):
      Keep all new/tightened assertions folded into the existing test functions and parametrized matrices in `services/forge/tests/test_forge_auth_hardening.py` (no standalone per-finding test functions, no edits to `test_forge_auth_login.py`, `conftest.py`, or `test_dashboard_grid_prefs.py`).

      (a) Strict Header-Over-Session Precedence & Exact Request Bearer Binding (`middleware.py:_header_bearer`, `_authorize`; settles #367, supersedes #357 item 2):
      - On protected routes, any presented `Authorization` or `X-Context-Token` header is the SOLE credential evaluated for the request. A live browser session NEVER covers for a presented header (valid, malformed/ambiguous, rejected by verifier, or insufficiently privileged) and is NEVER consulted or mutated when a credential header is present.
      - Valid single header (`Authorization: Bearer <T>` or `X-Context-Token: <T>`):
        1. **Without a browser session** (closes F003-IMPL-4): returns `200`, binds exact `<T>` in `resolve_operator_bearer_string()` (never `CU_FORGE_BOOTSTRAP_BEARER`), and sets no session cookie.
        2. **With a distinct live browser session** (different user/bearer): returns `200`, binds exact `<T>` (never the session bearer, never bootstrap), and preserves the distinct live browser session intact (subsequent headerless request still returns `200` with the session's bearer).
        3. **Valid header lacking required permission (`TRACE_READ`) alongside a live privileged browser session (`ADMIN_READ`)**: returns `403 FORBIDDEN` (`admin:read required`), never falls back to the privileged session, and preserves the live browser session intact.
      - Public routes (`/static/probe`, `/login/`, `/logout/`, `/healthz`): run inside HTTP request scope with `resolve_operator_bearer_string() == ""` even when valid headers or `CU_FORGE_BOOTSTRAP_BEARER` are present. `/login/` inspects only `request.session` (headers never open or redirect a browser session). Outside HTTP requests, `resolve_operator_bearer_string()` restores `CU_FORGE_BOOTSTRAP_BEARER` via `finally`.

      (b) Complete Rejected-Header Matrix (Both No-Session AND Distinct Live Browser Session; Both `application/json` AND `text/html`):
      Every row below MUST be tested with `logged_in in (False, True)` (using a distinct non-revoked live session user when `True`) AND `accept in ("application/json", "text/html")`, returning `401` with `code == "UNAUTHENTICATED"` and `WWW-Authenticate: Bearer` (NEVER `200`, NEVER `302` `/login/` redirect even for `text/html`), and preserving the distinct live browser session intact afterward:
      1. Equal dual headers: `[("Authorization", "Bearer TOKEN"), ("X-Context-Token", "TOKEN")]`.
      2. Conflicting dual headers: `[("Authorization", "Bearer forged"), ("X-Context-Token", "TOKEN")]` (proves no fall-through from bad `Authorization` to valid `X-Context-Token`).
      3. Duplicate `Authorization`: `[("Authorization", "Bearer TOKEN"), ("Authorization", "Bearer TOKEN")]` (kills `middleware.py:74` checking only `X-Context-Token`).
      4. Duplicate `X-Context-Token`: `[("X-Context-Token", "TOKEN"), ("X-Context-Token", "TOKEN")]`.
      5. Non-Bearer scheme: `[("Authorization", "Basic TOKEN")]`.
      6. Empty Bearer value: `[("Authorization", "Bearer ")]`.
      7. Blank `X-Context-Token`: `[("X-Context-Token", "   ")]`.
      8. Prefixed `X-Context-Token`: `[("X-Context-Token", "Bearer TOKEN")]`.
      9. Malformed/unsigned `X-Context-Token`: `[("X-Context-Token", "forged")]`.
      10. Structurally well-formed explicitly revoked `Authorization`: `[("Authorization", "Bearer REVOKED")]` where `REVOKED` is a validly signed distinct token (`user_id="revoked"`) with `contextunity:revoked:rev-revoked` set in `forge_revocation_redis` (closes F003-IMPL-3).
      11. Structurally well-formed explicitly revoked `X-Context-Token`: `[("X-Context-Token", "REVOKED")]` (closes F003-IMPL-3).
      - Legacy `request.session["context_token"]` planted on a public route MUST continue to be ignored on headerless protected requests (`401` JSON).

      (c) Single Async Verifier Verdict Parity & `POST /login/` Gate (`operator_bearer.py`, `login.py`):
      - Keep all 17 existing posture/binding/expiry/revocation/Redis parity rows in `test_headers_and_login_share_one_verdict` (`POST /login/`, `Authorization`, and `X-Context-Token` sharing one verdict across `LOCAL_HMAC`, `LOCAL_WITH_SHIELD`, `PRODUCTION_HMAC`, `PRODUCTION_SHIELD`, explicit revocation, project-epoch revocation, Redis unreachable/disabled/non-default-URL fail-closed, missing/mismatched bindings, and `None`/`NaN`/`Inf` expiry).
      - Confirm #357 items: (1) legacy unbound project-token normalization (`LEGACY_PROJECT_BINDING_MIGRATION_ENABLED` / `replace(token, project_binding=binding)`) stays explicitly outside F-003 proof per #350; (3) no-expiry tokens fail closed; (4) `POST /login/` fails closed when Redis is enabled and unreachable.
      - Prove `POST /login/` rejects a valid, non-revoked, non-expired token lacking `Permissions.ADMIN_READ` (e.g. `TRACE_READ`) with `401` and establishes no browser session (kills `login.py:92` permission check removal).

      (d) Browser Session Lifecycle, Revocation, Post-Await Expiry & Liveness (`operator_bearer.py:resolve_browser_session`, `login.py`):
      - Revoked open browser session (`test_revocation_closes_an_open_browser_session`) MUST cover ALL THREE paths:
        1. `("/probe/", "application/json", 401)` — protected JSON returns `401`.
        2. `("/probe/", "text/html", 302)` — protected HTML returns `302` redirecting to `/login/?next=%2Fprobe%2F` (closes blueprint edge case #1 HTML branch).
        3. `("/login/", "text/html", 200)` — login page renders form (`200`), not `302`.
        In all three cases: cookie drops BOTH `SESSION_AUTH_KEY` and `SESSION_ID_KEY`, and `ForgeSessionStore.revoke` runs server-side so clearing the Redis revocation key and replaying the stolen cookie still returns `401`.
      - Concurrent session close during revocation `await` (`test_session_closed_during_verification_is_not_used`) rejects `/probe/` (`401`, cookie stripped of `SESSION_AUTH_KEY`) and renders `/login/` (`200`).
      - Token expiring during verification `await` (`test_token_expiring_during_verification_is_rejected`) rejects both `POST /login/` (`401` without `ValueError`) and protected header request (`401`).

      (e) Unsafe-Method Authorization & SRI Pinning (Retained Unchanged):
      - Keep the existing unsafe-method `ADMIN_WRITE` vs `/grid/preferences/` `ADMIN_READ` matrix, explicit `write_paths` override test, and full template + live rendered SRI/CSP test unchanged.

      3. Explicit Boundaries, Self-Mutation Proof & Budget:
      - **Zero production code changes** (`+63` net prod LOC unchanged). Do not modify `conftest.py` (`#350` URL-guarded fixture stays exact), `test_dashboard_grid_prefs.py`, `test_forge_auth_login.py`, `auth/login.py:19` (U2-107 owned by P-304), or `_session_verifiers` caching semantics (`#350` ruling).
      - **Mandatory builder self-mutation proof before submitting `build`** (copy-aside + SHA-256 restore verification; run against `services/forge/tests/test_forge_auth_hardening.py` + `test_forge_auth_login.py`):
        1. `auth/middleware.py:133`: fall back to `resolve_browser_session` when a compact 3-part header fails verification -> killed by `REVOKED` rows (both `Authorization` and `X-Context-Token`).
        2. `auth/middleware.py:74`: drop duplicate `Authorization` check -> killed by duplicate `Authorization` row.
        3. `auth/middleware.py:133`: prefer live session over valid header (exact forwarding or permission) -> killed by `test_request_binds_exactly_the_header_token_and_never_the_bootstrap`.
        4. `auth/middleware.py:137`: drop `header is None` from HTML redirect guard -> killed by rejected header rows on `text/html`.
        5. `auth/middleware.py:137`: skip HTML redirect when `header is None` -> killed by revoked browser session `("/probe/", "text/html", 302)` row.
        6. `auth/login.py:92`: remove `not verified.has_permission(Permissions.ADMIN_READ)` -> killed by `POST /login/` `TRACE_READ` rejection.
        7. Reconfirm #363/#377 post-await mutations (`operator_bearer.py:104`, `122`, `124`; `login.py:92` `token_ttl <= 0`) still fail.
      - **Budget**: Current candidate is `460` net LOC (`+63` prod + `+16` `conftest.py` + `+3` `test_dashboard_grid_prefs.py` + `+378` `test_forge_auth_hardening.py`) against `#364`'s `470`. Expressing the complete behavior set above cleanly with standard multi-line ruff formatting requires ~`+26` to `+36` net lines in `test_forge_auth_hardening.py` (`~486-496` net LOC total, well under `2x` blueprint `max_net_loc` = `720`). Raising `approved_max_net_loc` to `510` on `task:forge-http-auth-revocation-and-sri` (companion JSON approval entry); zero production LOC growth permitted.
    - '{"approved_max_net_loc":510,"reason":"Rearchitect complete credential and session behavior set for forge-http-auth-revocation-and-sri adds ~26-36 net test LOC in test_forge_auth_hardening.py (revoked well-formed headers over live session, no-session + live-session exact forwarding, underprivileged-header 403 non-fallback, duplicate Authorization + conflicting dual headers, HTML revoked-session 302 redirect + cookie cleanup, and login_submit ADMIN_READ gate) onto the 460 net LOC candidate (+63 prod unchanged, +16 conftest.py, +3 test_dashboard_grid_prefs.py, +378 test_forge_auth_hardening.py). Ceiling 510 stays well under 2x blueprint max_net_loc (720) with zero production growth."}'
    - |-
      Rearchitect Decision #2 for task `forge-http-auth-revocation-and-sri` (F-003 AC-1 / AC-4 / U2-008 / U2-014 / `INV-FORGE-SINGLE-ASYNC-AUTH-VERIFIER` / `INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT`; closes finding #392 `F003-IMPL-5` and completes the full branch/ordering proof set against #382):

      1. Production Audit & Systematic Scratch-Copy Mutation Sweep (143 mutations):
      - Production code remains sound, minimal, and complete (+63 net prod LOC across 8 tracked files; 0 `AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER` hits; 0 observed runtime defects in #392). **Zero production edits are needed.**
      - Systematically mutated every branch, guard, side effect, and ordering across `auth/operator_bearer.py` (39), `auth/middleware.py` (74), `auth/login.py` (16), `auth/web_security.py` (8), `dashboard/render.py` (2), `base.html` (2), and `agent_hierarchy_body.html` (2) in an isolated scratch copy outside the worktree against the current 104-test auth/prefs suite (`test_forge_auth_hardening.py`, `test_forge_auth_login.py`, `test_dashboard_grid_prefs.py`): **97 killed**, **13 real #382/F-003 proof gaps**, and **33 survivors explicitly requiring no further proof**.

      2. Complete Closure Requirements (All 13 Remaining Proof Gaps — `services/forge/tests/test_forge_auth_hardening.py` ONLY):
      Keep all existing #382 rows/assertions intact (zero weakened assertions, zero standalone per-finding tests, zero edits to production files, `conftest.py`, `test_forge_auth_login.py`, or `test_dashboard_grid_prefs.py`). Fold all 6 targeted closures below into the existing test functions and parametrized matrices (verified 13/13 killed in a scratch prototype at 436 file lines / 518 candidate net LOC, Ruff clean):

      (a) No-Browser-Session Consultation / Non-Mutation Across All Header & Public Paths (closes #392 `F003-IMPL-5` + 4 siblings: `middleware.py:129`, `:152`, `:143`, `:132`, `:124`):
      - In `test_request_binds_exactly_the_header_token_and_never_the_bootstrap` (both `Authorization: Bearer ` and `X-Context-Token`), keep the existing active-`live` checks (valid header -> `(200, caller)`, `weak` header -> `403`, headerless -> `live`).
      - Then revoke `live` independently in `forge_revocation_redis` (`contextunity:revoked:rev-live = "1"`) and exercise all four non-session paths with the revoked browser cookie attached:
        1. Valid `caller` header -> `(200, caller)` (kills eager consult before `if header is None:` at `middleware.py:129` [#392] and consult on valid `200` header at `:152`).
        2. Valid underprivileged `weak` (`TRACE_READ`) header -> `403` (kills consult on `403` header path at `middleware.py:143`).
        3. Rejected headers — BOTH compact 3-part revoked `f"{prefix}{live}"` AND blank `"   "` (hitting `_header_bearer -> ""`) -> `401` (kills consult on rejected `401` header path at `middleware.py:132`).
        4. Public route `/static/probe` with valid header -> `(200, "")` (kills eager consult before `_is_public_path` at `middleware.py:124`).
      - Assert cookie claims STILL contain BOTH `SESSION_AUTH_KEY` and `SESSION_ID_KEY`.
      - Delete `contextunity:revoked:rev-live` from Redis and assert headerless `GET /probe/` still returns `live` (proving the server-side `ForgeSessionStore` entry was never revoked).

      (b) Same-Context `ContextVar` `finally` Restoration (closes #382(a) & concurrency contour: `operator_bearer.py:45`, `middleware.py:118`, `middleware.py:117`):
      - Root cause of survival: `TestClient` runs ASGI on an AnyIO worker thread, so calling `resolve_operator_bearer_string()` on the pytest main thread never observed `ForgeAuthMiddleware.dispatch`'s `ContextVar` mutations.
      - Wrap `app` inside `_client()` with a minimal same-context ASGI wrapper capturing `before = resolve_operator_bearer_string()` before `await app(scope, receive, send)` and asserting `resolve_operator_bearer_string() == before` in `finally:` (kills no-op `reset_request_operator_bearer` at `operator_bearer.py:45` and omitted reset at `middleware.py:118`).
      - Add a query-gated failure branch (`if "fail" in request.query_params: raise RuntimeError("boom")`) to `/static/probe` and invoke `with pytest.raises(RuntimeError, match="boom"): _ = client.get("/static/probe?fail=1", headers=headers)` in `test_request_binds_exactly_the_header_token_and_never_the_bootstrap` (kills moving reset outside `finally:` at `middleware.py:117`).

      (c) Conflicting Dual Headers — Both Directions (closes #328 / #382(b)(2): `middleware.py:74`):
      - Add `[("Authorization", "Bearer TOKEN"), ("X-Context-Token", "forged")]` to the existing `headers` matrix in `test_rejected_header_credentials_get_401_even_with_a_live_session` (kills falling through to valid `Authorization` when `X-Context-Token` conflicts).

      (d) Browser-Session Unsafe-Method `ADMIN_WRITE` Enforcement (closes #328 / #382(e): `middleware.py:142`):
      - In `test_request_binds_exactly_the_header_token_and_never_the_bootstrap` while `live` (`ADMIN_READ`) is active, assert `client.post("/probe/", headers={"X-CSRFToken": client.cookies["csrftoken"]}).status_code == 403` (kills bypassing `_required_permission` when `header is None`).

      (e) Unauthenticated `/api/` HTML Non-Redirect Conjunct (closes modified `middleware.py:137` conjunct):
      - Add `("/api/chart-data/", "text/html", 401)` to the existing parametrized matrix in `test_revocation_closes_an_open_browser_session` (kills removing `not path.startswith("/api/")` from `middleware.py:137`).

      (f) Complete Cookie Key Cleanup Across All `resolve_browser_session` Failure Paths (closes #382(d): `operator_bearer.py:125-126`):
      - In `test_session_closed_during_verification_is_not_used`, assert `SESSION_ID_KEY.encode() not in _session_claims(client)` alongside `SESSION_AUTH_KEY` (kills omitting `SESSION_ID_KEY` pop on post-await close).
      - In `test_revocation_closes_an_open_browser_session`, replay `stolen_cookie` via `headers={"Cookie": f"session={stolen_cookie}"}` (avoiding httpx2 domain `CookieConflict`) and assert BOTH `SESSION_AUTH_KEY` and `SESSION_ID_KEY` are absent from `_session_claims(client)` (kills skipping cookie cleanup when `store.get(session_id)` is already `None`).

      3. Clauses & Defensive Guards Explicitly Requiring NO Further Proof (Authoritative Review Boundary):
      The remaining 33 surviving mutations from the 143-mutation sweep require NO additional tests and MUST NOT be raised as blocking findings in `impl_review`:
      - Explicitly excluded by #350/#382(c): `operator_bearer.py:101` (`replace(token, project_binding=binding)`, legacy migration only).
      - Production-equivalent under real Core/Forge singletons & stores: `operator_bearer.py:71,102` (`config=None` fallback to `_core_config`, which `ServiceConfigRegistry.set` keeps identical to `ForgeConfig`), `middleware.py:121` (`self._config or get_config()` — `create_app()` always passes `config=None`), `operator_bearer.py:122` (`store.get(session_id) is not None` vs `== bearer` — `ForgeSessionStore` generates unique 256-bit IDs with no overwrite API), `web_security.py:82` (`pin_script_integrity` HTMX iteration — `base.html` already hard-pins HTMX and `TM-01`/`TM-02` cover it; `pin_script_integrity` owns runtime ECharts tags, covered by `WS-02..04`/`RN-02`).
      - Static type-narrowing & unreachable defensive checks: `operator_bearer.py:81` (`is_token_payload_dict` TypeGuard for `basedpyright`), `operator_bearer.py:97` (`TypeError`/`ValueError` catch on validly-signed corrupt JSON payloads — unreachable from `serialize_token`; `PermissionError` is proven), `operator_bearer.py:114,118` and `login.py:65` (`SESSION_AUTH_KEY`-without-`SESSION_ID_KEY`, `SESSION_ID_KEY`-without-`SESSION_AUTH_KEY`, or browser session lacking `ADMIN_READ` — no production route can create these states).
      - Unchanged pre-F-003 surfaces outside F-003 ACs: `middleware.py:35` (`/healthz`), `middleware.py:65` (`/static/` prefix boundary), `middleware.py:82-86` (`_wants_html` internal `Accept` combinations), `login.py:82` (empty-token flash-message fast-path, still returns 401), `login.py:102` (`store.create(ttl_seconds=token_ttl)` in-memory eviction cap; login `token_ttl <= 0` and request `is_expired()` are both proven), `login.py:110-117` (untouched `logout()`).
      - Defensive whitespace trimming & non-contracted scheme casing: `.strip()` in `operator_bearer.py:40,56`, `middleware.py:77,79`, `login.py:80`, and `Authorization` scheme casing (`middleware.py:79` `Bearer` vs `bearer`; non-Bearer schemes like `Basic` ARE proven rejected).
      - Inverted/synthetic branches absent from production code: accepting differing duplicates while rejecting identical duplicates (`middleware.py:74`), synthetic `/api/` 401 bypassing `_missing_auth`, and synthetic `not sep` branch on `partition(" ")`.

      4. Mandatory Builder Self-Mutation Checklist & Budget:
      - Before submitting `build`, builder must confirm (via copy-aside + SHA-256 restore check, or scratch copy) that all 13 mutations in Section 2(a)-(f) fail `services/forge/tests/test_forge_auth_hardening.py` while all 104+ auth/prefs tests, `ruff`, `basedpyright --warnings`, and `acdd verify` pass.
      - Budget: Current candidate is `496` net LOC (`+63` prod unchanged, `+16` `conftest.py`, `+3` `test_dashboard_grid_prefs.py`, `+414` `test_forge_auth_hardening.py`) against `#383`'s `510`. Clean multi-line ruff-formatted closure of all 13 gaps adds ~`+22` net test LOC (`~518` total), so `approved_max_net_loc` rises modestly to `530` on `task:forge-http-auth-revocation-and-sri` (companion JSON approval posted; zero production LOC growth; well under `2x` blueprint `720`).
    - '{"approved_max_net_loc":530,"reason":"Rearchitect decision #396 closes finding #392 (F003-IMPL-5) and all 12 remaining #382/F-003 mutation-proven test gaps in test_forge_auth_hardening.py (+~22 net test LOC onto the 496 net LOC candidate -> ~518 total; zero production growth, +63 prod unchanged, +16 conftest.py, +3 test_dashboard_grid_prefs.py). Ceiling 530 stays well under 2x blueprint max_net_loc (720) with clean multi-line ruff formatting and no weakened assertions."}'
    - |-
      Rearchitect Decision for task `forge-prefs-rollback-and-honest-charts` (F-003 AC-3 / AC-4 / AUD-002 U2-050 / Forge side of U2-076 / `INV-FORGE-PREFS-TRANSACTION-ISOLATION` / `INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT`; supersedes Decision #328 section 4's manual-rollback mechanism; resolves findings #407, #414 and note #405):

      1. Root-Cause Diagnosis:
      - Chart honesty changes (`context_types.py`, `pages/builders.py`, `test_dashboard_routes.py`, -5 net prod LOC, 0 `AUDIT-FORGE-CHART-NO-HARDCODED-ZERO-OUTCOMES` hits) and `core.parsing.json_loads` burn-down in `host.py` (0 `AUDIT-PARSING-JSON-LOADS-SINGLE-OWNER` hits) are sound and verified green in #407/#414 (including `as_int` bool narrowing per slice). Keep them unchanged.
      - Two review rejections (#407, #414) occurred because keeping legacy implicit transactions (`isolation_level=""`) plus a manual Python cleanup state machine (`_write` -> `execute` -> `commit` -> `except BaseException: rollback -> close` -> entry `rollback` preflights in `_write`/`get`) creates a recurring `non_atomic_mutation` class:
        (a) `F003-PREFS-IMPL-1`: chained interruption inside Python `rollback()` + `close()` under `suppress(BaseException)` exits `_lock` with `in_transaction=True` and holds a SQLite write lock until a later preference call; and a transient `rollback()` error closes the shared handle until Forge restarts (#405 item 3).
        (b) `F003-PREFS-IMPL-3`: in SQLite legacy mode, DDL (`CREATE TABLE`) runs in autocommit before `commit()`, so a constructor failure after `execute()` publishes `grid_prefs`.
        (c) `F003-PREFS-IMPL-4`: adding defensive entry `rollback()` preflights to `_write` and `get` created two extra lock-placement mutation surfaces (M6/M7) that silently discard concurrent valid saves if hoisted outside `_lock`.

      2. Empirical Python 3.13.9 / SQLite 3.50.4 Findings (verified in scratch dir; `requires-python = "==3.13.*"`, `journal_mode=delete`, `threadsafety=3`):
      - Legacy `execute()` + `commit()`: traces `['BEGIN ', 'INSERT ...', 'COMMIT']`; `SQLITE_BUSY` on `COMMIT` leaves `in_transaction=True` and the next save commits `'failed'` (reproduces U2-050).
      - Legacy `with conn:`: on Python 3.13.9, DML `SQLITE_BUSY` traces `['BEGIN ', 'INSERT ...', 'COMMIT', 'ROLLBACK']` (`in_transaction=False`) — correcting Decision #328 section 4 and confirming note #405 item 1 — **but** DDL `CREATE TABLE` still traces `['CREATE TABLE ...']` in autocommit with no transaction.
      - PEP 249 `autocommit=False`: traces `['INSERT/CREATE ...', 'COMMIT', 'ROLLBACK', 'BEGIN']` — immediately opens a new transaction (`in_transaction=True`) after every commit/rollback, so even read-only `SELECT` (`get()`) acquires a `SHARED` read lock that blocks independent writers (`BEGIN IMMEDIATE` -> `SQLITE_BUSY`).
      - PEP 249 `autocommit=True`: every `SqlitePrefs` statement (`CREATE TABLE IF NOT EXISTS`, `SELECT`, `INSERT ... ON CONFLICT DO UPDATE`) is a single SQL statement executed inside SQLite C's implicit atomic statement transaction (`SQL trace: [stmt]` only). Empirically verified across commit-phase `SQLITE_BUSY` (concurrent `SHARED` read lock), execute-phase `SQLITE_BUSY` (`BEGIN IMMEDIATE`), insert, overwrite, 300 KB page-cache spill (`PRAGMA cache_size=2`), `CREATE TABLE IF NOT EXISTS` under `SQLITE_BUSY`, and `SQLITE_INTERRUPT` (`set_progress_handler`): SQLite C atomically rolls back inside `execute()` before returning/raising, leaving `in_transaction=False`, zero held read/write lock (independent 3rd connection immediately executes `BEGIN IMMEDIATE; INSERT; COMMIT`), and a healthy reusable connection.
      - `PRAGMA busy_timeout` directly reflects `sqlite3.connect(timeout=...)` (`0` ms for `timeout=0`, `5000` ms for default `timeout=5.0`).
      - Bare `self._conn.execute(...).fetchone()` in CPython 3.13 immediately releases the temporary cursor and its `SHARED` lock (independent writer succeeds immediately).
      - Thread safety: 8 concurrent threads on a shared `autocommit=True` connection WITHOUT `threading.Lock` produced 7 failures (`sqlite3.InterfaceError: bad parameter or other API misuse` + corrupt `AssertionError` reads); WITH `threading.Lock`, 0 errors. 8 concurrent threads using per-operation `autocommit=True` connections WITHOUT `threading.Lock` hit 6 `OperationalError: database is locked` failures in rollback-journal mode.

      3. Chosen Seam Replacement (`services/forge/src/contextunity/forge/dashboard/host.py`, net +7 LOC vs HEAD; +2 net prod LOC across task):
      - Replace the manual Python transaction/cleanup design with **SQLite native PEP 249 `autocommit=True` on the shared locked connection**:
        - `SqlitePrefs.__init__(self, db_path: Path, *, timeout: float = 5.0)`: open `sqlite3.connect(str(db_path), timeout=timeout, check_same_thread=False, autocommit=True)`. Call `self._init_schema()` inside `try ... except BaseException: self._conn.close(); raise` (prevents FD leak on failed init without a synthetic `suppress` layer).
        - `SqlitePrefs._init_schema(self)`: execute single-statement `CREATE TABLE IF NOT EXISTS grid_prefs (...)` directly (no `commit()`, no redundant `with self._lock:` since `self` is unshared during `__init__`).
        - Delete `_write()`, `from contextlib import suppress`, all `self._conn.commit()`, all `self._conn.rollback()`, and the write-error `self._conn.close()` fallback.
        - `SqlitePrefs.save(...)`: single `INSERT ... ON CONFLICT(subject_id, grid_id) DO UPDATE SET ...` inside `with self._lock:`.
        - `SqlitePrefs.get(...)`: single `SELECT ...` + `.fetchone()` inside `with self._lock:`.
        - `SqlitePrefs.close()`: `self._conn.close()` inside `with self._lock:`.
      - Satisfies `F-003` `INV-FORGE-PREFS-TRANSACTION-ISOLATION`, `AC-3`, and `AUD-002 U2-050` strictly without weakening any contract: failed writes roll back inside SQLite C before `_lock` releases, zero transaction or lock can linger, failed saves never brick the store, and `CREATE TABLE` is atomic with zero post-DDL `commit()` gap.

      4. Rejected Alternatives:
      - (a) Retain shared connection + explicit `BEGIN`/`COMMIT`/`ROLLBACK` + cleanup layers (legacy or `isolation_level=None`): steelman — supports multi-statement writes and literal #328 mechanism; killer evidence — two review rounds (#407, #414) proved multi-step Python cleanup cannot exclude chained `BaseException` interruption without entry preflights, while every `SqlitePrefs` operation is a single SQL statement; revisit_when — `SqlitePrefs` requires atomic multi-statement transactions.
      - (b) Shared connection with `autocommit=False`: steelman — PEP 249 transaction wraps DDL+DML; killer evidence — empirically proven to keep `in_transaction=True` after `SELECT`, holding `SHARED` read locks that block independent writers; revisit_when — never for read/write shared handle.
      - (c) Per-operation `autocommit=True` connections (without or with `_lock`): steelman — no persistent connection handle; killer evidence — without `_lock`, empirically fails under 8-thread rollback-journal contention (6 `SQLITE_BUSY` errors); with `_lock`, pays open/schema-parse/close I/O on every dashboard read, breaks `SqlitePrefs(Path(":memory:"))`, makes `SqlitePrefs.close()` / `app.py` lifespan cleanup artificial, diverges from AC-3's shared-connection contract, and reintroduces `finally: close()` on every read/write; revisit_when — `SqlitePrefs` moves off local SQLite or drops shared-handle/in-memory compatibility.
      - (d) Legacy `with self._conn:`: steelman — 1-line C rollback on Python 3.13.9 DML; killer evidence — prohibited by slice negative boundary, leaves DDL in autocommit (`F003-PREFS-IMPL-3`), and still opens multi-step `BEGIN`/`COMMIT`/`ROLLBACK` transactions per write; revisit_when — never while `autocommit=True` is available on Python 3.13.

      5. Definite Interruption Contract Boundary (authoritative for `build` and `impl_review`):
      - **In-contract (covered & tested)**:
        1. `SQLITE_BUSY` during `save()` (commit-phase `SHARED` lock and execute-phase `BEGIN IMMEDIATE`, insert & overwrite, including cache spill) -> SQLite C rolls back atomically before `_lock` releases, propagates `OperationalError`, `in_transaction` is `False`, immediate `get()` sees prior state, independent 3rd connection immediately completes `BEGIN IMMEDIATE; INSERT; COMMIT`, shared handle stays usable for subsequent saves.
        2. `SQLITE_BUSY` during `__init__`/`_init_schema()` -> SQLite C rolls back atomically, `grid_prefs` is absent from `sqlite_schema` on an independent connection BEFORE any reopening `SqlitePrefs(...)`, zero lock held, `self._conn` is closed, propagates `OperationalError`.
        3. SQLite-level statement interruption (`SQLITE_INTERRUPT` via `set_progress_handler`/`conn.interrupt()`) during `save()` -> SQLite C rolls back atomically, `in_transaction` is `False`, zero lock held, shared handle stays usable, propagates `OperationalError("interrupted")`.
        4. Python `BaseException` (`KeyboardInterrupt`/`SystemExit`) during `_init_schema()` -> `grid_prefs` absent, `self._conn` closed before re-raising original `BaseException`.
        5. Python `BaseException` arriving before `save()` enters C `execute()`, or POSIX `SIGINT` arriving during C `sqlite3_step()` -> `with self._lock:` releases lock cleanly; C statement either commits or rolls back atomically with `in_transaction=False` and zero held lock.
        6. Hard process crash (`SIGKILL`/power loss) -> SQLite rollback-journal atomic recovery on reopen.
      - **Explicitly OUT OF SCOPE**:
        1. Synthetic chained double-faults injected inside `Connection.close()` during failed `__init__` cleanup (e.g., `SQLITE_BUSY` in `execute` followed by `SystemExit` in `close()`): under `autocommit=True` no transaction or write lock exists once `execute()` fails, so `close()` failure cannot violate transaction isolation; do not add a `suppress(BaseException)` wrapper around `self._conn.close()`.
        2. Asynchronous `BaseException` injected inside `threading.Lock.__exit__` or shutdown `Connection.close()`.
        3. Synthetic test doubles violating `autocommit=True` (e.g., issuing manual `BEGIN` or mutating `autocommit=False` behind `SqlitePrefs`).
        4. Multi-statement / cross-row transactions.

      6. Scratch-Verified Mutation Proof (21/21 killed, 0 survivors; Ruff clean; `basedpyright --warnings` 0 errors/0 warnings) & Complete Test Contract (`services/forge/tests/dashboard/test_prefs_and_charts_honesty.py`, ~328 LOC):
      - Implementation typing note: use thin composition proxies (`_InterruptSchemaProxy`, `_ConnProxy`, `_CursorProxy`) delegating to real `sqlite3.Connection`/`Cursor` (rather than subclassing `sqlite3.Connection.execute`) so `basedpyright --warnings` stays at 0 errors / 0 warnings with zero `Any`/`cast`/`# type: ignore`.
      - Required test seams in `test_prefs_and_charts_honesty.py` (alongside existing `test_dashboard_grid_prefs.py`, `test_dashboard_grid_render_host.py`, `test_dashboard_routes.py`, `test_state_db_paths.py`):
        1. `test_failed_save_rolls_back_and_leaves_store_reusable` (5-row matrix: `commit-insert`, `commit-overwrite`, `execute-insert`, `execute-overwrite`, `interrupt`): real SQLite connections via transparent `_spy_connect`; asserts `conn.autocommit is True`, `PRAGMA busy_timeout` == `(0,)` for `timeout=0` and `(5000,)` for default `timeout=5.0`; reproduces real rollback-journal `SHARED` read-lock `SQLITE_BUSY`, `BEGIN IMMEDIATE` `SQLITE_BUSY`, and `set_progress_handler` `SQLITE_INTERRUPT`; asserts `not conn.in_transaction` immediately, `prefs.get(...) == stored` immediately, independent 3rd connection immediately executes `BEGIN IMMEDIATE; INSERT 'third'; COMMIT`, next save on same `SqlitePrefs` succeeds, and reopened DB has exact expected rows `[stored, expected_other, _OLD, _NEW]`.
        2. `test_failed_schema_init_publishes_nothing_and_closes_connection` (2-row matrix: `schema-busy` real 2-conn `SHARED` lock, `schema-interrupted` `KeyboardInterrupt` via `_InterruptSchemaProxy`): asserts primary exception propagates, opened handle raises `sqlite3.ProgrammingError` on `SELECT 1` (closed on both `OperationalError` and `BaseException`), `sqlite_schema` contains only `[("seed",)]` on independent connection BEFORE any reopening `SqlitePrefs`, and independent connection immediately executes `BEGIN IMMEDIATE; INSERT; COMMIT`.
        3. `test_lock_serializes_concurrent_get_save_and_close_across_threads` (4-row matrix: `save-vs-save`, `save-vs-get`, `save-vs-close`, `get-vs-close`): real OS threads + real `threading.Lock` (non-blocking acquire probe signaling only when contender actually blocks, eliminating timing races and sleeps) + `_ConnProxy`/`_CursorProxy` pausing T1 inside `execute()` (`save`) or `fetchone()` (`get`) and counting `active > 1` overlaps across `execute`/`fetchone`/`close`; asserts zero errors, zero overlaps, and persisted rows on reopen.
        4. Chart honesty seams (retained verbatim from candidate): `test_chart_counts_a_failed_trace_only_in_the_measured_total` (real `SqliteBrainStore` + `SqliteAdminStorageClient` with failed traces for `acme` and `other` -> 200 `{labels, total: [1]}`) and `test_chart_reports_only_what_brain_measured` (5-row matrix: `missing`, `empty`, `not-a-list`, `two-hours` bool->0 via `as_int`, `brain-fails`).
      - Scratch mutation sweep results (21/21 killed, 0 survivors):
        - `M01` remove `autocommit=True`, `M02` legacy + `commit()` (U2-050), `M03` `autocommit=False`, `M04` legacy `with self._conn:`, `M05` drop `timeout=timeout`, `M06` default `timeout=0.0`, `M07` remove `check_same_thread=False`, `M08` drop `__init__` `close()` on error, `M09` narrow `__init__` `BaseException` -> `Exception`, `M10` drop `_lock` on `save`, `M11` drop `_lock` on `get`, `M12` move `.fetchone()` outside `_lock`, `M13` drop `_lock` on `close`, `M14` unshared `threading.Lock()` in `save`, `M15a`/`M15b` drop `coalesce` on `col_presets`/`searches` update, `M16`/`M17` drop `except ValueError` in `_parse_col_presets`/`_parse_searches`, `M18` add fabricated `failed: []` in `builders.py`, `M19` `int()` instead of `as_int()` for bool count, `M20` drop `tenant_id` forwarding in `chart_data_payload`.
    - '{"approved_max_net_loc":350,"reason":"Rearchitect simplifies host.py to native PEP 249 autocommit=True (net prod LOC drops from +13 to +2: host.py +7, context_types.py -2, builders.py -3, test_dashboard_routes.py 0), while closing #414 F003-PREFS-IMPL-3 and F003-PREFS-IMPL-4 with deterministic zero-sleep real-thread lock exclusivity across save/get/close and independent-connection schema-init atomicity + handle-close tests in test_prefs_and_charts_honesty.py (~328 Ruff-formatted, basedpyright-clean lines -> ~330 net LOC total, 21/21 mutants killed). Ceiling 350 (1.25x blueprint 280, well under 2x=560) provides ~20 lines of formatting headroom with zero production growth."}'
    - '@all Clarification of decision 421 section 5: in-contract item 4 (grid_prefs absent after KeyboardInterrupt in _init_schema) applies only when the interrupt arrives before SQLite completes the statement. Builder probe: an interrupt raised just after execute() returns leaves the committed, empty table, which CREATE TABLE IF NOT EXISTS reuses. Item 5 (either commits or rolls back) governs. In both cases the connection is closed and no lock remains. Reviewers should verify this independently; no verdict is implied.'
    - 'Operator APPROVED: rebase run/wave0-f003 onto current main (df433767), rebind wave0-f003 to the new workflow (acdd sync --rebind-workflow --rebind-base), rebuild the shared code-map index if needed, and complete reconcile -> run_tests -> integration_review -> handoff without modifying main branch or running git push.'
    - |-
      @coordinator Supervisor ruling on integration_review rejection #490 (run=wave0-f003, HEAD 8b69d9d8; re: decision #328, deferrals #436/#437, F-003 AC-2/AC-4, AUD-002 U2-014/U2-077):

      1. F003-INT-02 (__main__.py & debug-cases dispatch) — ADMIT __main__.py ONLY (not test_app.py):
      - Live verification: services/forge/pyproject.toml:30 points `contextunity-forge` at `contextunity.forge.__main__:main`; `cli/app.py:21-28` registers 8 Typer commands including `debug-cases` (`cli/debug_case.py:119`), whereas `__main__.py:11-21` hardcodes 7 names in `_CLI_SUBCOMMANDS` and omits `debug-cases`, routing `contextunity-forge debug-cases --json` to `_run_http()`. Because AUD-002 U2-077 cites both `debug_case.py:64` and `:98` and F-003 AC-2 / decision #328 section 3 cover all 6 modules (8 commands), deferral #436 cannot waive this gap.
      - Scope admission: Coordinator adds `services/forge/src/contextunity/forge/__main__.py` to F-003 `owners:` (1 line in already-touched `docs/specs/forge/F-003-forge-auth-cli-json-and-prefs-hardening.md`) and runs `acdd sync --run wave0-f003` before claiming `polish`. Do NOT admit `services/forge/tests/test_app.py`; put the entrypoint dispatch + end-to-end `debug-cases --json` proof in `services/forge/tests/test_forge_cli_json.py` (already in F-003 `owners:`), leaving `test_app.py` untouched and passing.
      - Minimal drift-proof fix (`__main__.py`): remove hardcoded `_CLI_SUBCOMMANDS`. When `len(sys.argv) > 1`, lazily import `contextunity.forge.cli.app.app` and derive command names directly from `cli_app.registered_commands` (`info.name or typer.main.get_command_name(info.callback.__name__)`) and `cli_app.registered_groups` (`group.name or group.typer_instance.info.name`). Keep `_run_cli()` and `_run_http()` intact and avoid importing `cli.app` on no-arg HTTP startup (`len(sys.argv) == 1`). Prototype verified 0 errors/0 warnings under `basedpyright --warnings` and yields all 8 commands (`conversations`, `debug-case`, `debug-cases`, `fault-spool-records`, `fault-spool-status`, `memory`, `status`, `traces`). Supersedes #436 and closes U2-077 through the shipped entrypoint.
      - Test contract (`test_forge_cli_json.py`): preserve all 16 existing `_SCENARIOS` lossless/human assertions; add entrypoint coverage proving every registered Typer command on `cli.app` (including `debug-cases`) routes `forge_main.main()` to `_run_cli` (never `_run_http`), no-arg and unknown args route to `_run_http`, and invoking `forge_main.main()` end-to-end with `["contextunity-forge", "debug-cases", "--tenant", "acme", "--json"]` against mocked `BrainAdminClient` emits exact `json_dumps(_CASES_JSON, indent=2) + "\n"` on captured stdout.

      2. F003-INT-01 (Dynamic ECharts load & SRI tag census) — CLOSABLE FULLY INSIDE F-003 FORGE OWNERS (no grid_view_spec change; closes AUD-002 U2-014):
      - Live verification & scratch Node v24.12.0 probe against shipped `.venv/.../grid_view_spec/static/grid_view_spec/gridviewspec.min.js` (grid-view-spec 2.3.0):
        * `hosts/assets.py:141-158` always writes `"chartsCdn": ECHARTS_SCRIPT_URL` into `#grid-view-config`, even on chartless pages (`/agents/`, `/traces/`, `/memory/`, `/debug-cases/`, and `/` when `traces_per_hour_json` is empty `[]`). All other `page_config` script keys (`agGridCdn`, `agGridPlugin`, `chartsPlugin`, `filterWorkspacePlugin`) are same-origin `/grid/static/...` (`'self'`). Forge registers zero HTMX/lazy/fragment chart swaps.
        * Across all 4 shipped `grid_view_spec` JS bundles, `loadScript(src, isReady)` (`tn` in `gridviewspec.min.js`) is the sole `document.createElement("script")` path, and it exits BEFORE creating a `<script>` element whenever (a) `!src` (`return Promise.resolve()`) OR (b) `document.querySelector('script[src="' + src + '"]')` matches an existing tag (polls only; never calls `createElement("script")`).
        * 7-case Node probe on shipped `gridviewspec.min.js` confirmed:
          - Baseline (no preloaded tag + `chartsCdn = ECHARTS_URL`): both `GridView.assets.ensureCharts()` and `GridView.boot(chartSwapRoot)` append unpinned `<script src="...echarts.min.js">` (`integrity: null, crossOrigin: null`), reproducing #490.
          - Pinned matching tag present + `chartsCdn = ECHARTS_URL`: `externalAppended == []` both when `window.echarts` loads later AND when SRI blocks `window.echarts` forever (both `ensureCharts()` and `boot()`).
          - No pinned tag + `chartsCdn = ""`: `externalAppended == []` on both `ensureCharts()` and `boot(chartSwapRoot)`.
      - Minimal single-owner fix (`services/forge/src/contextunity/forge/auth/web_security.py` ONLY; `dashboard/render.py` needs zero edits since `render.py:63` already passes every rendered document through `pin_script_integrity`):
        * After pinning bare `<script src="{url}"></script>` catalog tags, collect genuinely pinned script URLs (`src in PINNED_SCRIPTS`, exact `integrity == PINNED_SCRIPTS[src]`, `crossorigin == "anonymous"`) via stdlib `html.parser.HTMLParser`.
        * Locate `<script ... id="grid-view-config">...</script>`, parse with `contextunity.core.parsing.json_loads` + `is_json_dict`, clear any external URL (`bool(urlsplit(v).netloc)`) across `("chartsCdn", "agGridCdn", "chartsPlugin", "agGridPlugin", "filterWorkspacePlugin")` that is NOT in the pinned set (`""`), and re-serialize with `contextunity.core.parsing.json_dumps(parsed, ensure_ascii=False)` plus XSS-safe `<script>` escaping (`&`->`\u0026`, `<`->`\u003c`, `>`->`\u003e`).
        * Prototype verified 0 errors/0 warnings under `basedpyright --warnings`. Preserves `chartsCdn` on chart-bearing pages (`/`, `/agents/hierarchy/`, and out-of-scope `test_dashboard_grid_render_host.py:121`'s `/live-grid/`).
      - Required test proof (`services/forge/tests/test_forge_auth_hardening.py`):
        1. Replace `_SCRIPT_TAG` regex with a stdlib `html.parser.HTMLParser` census checking every `<script>` element independent of quote style (`"`, `'`, unquoted), attribute order, and tag/attribute casing, plus extracting `#grid-view-config` JSON.
        2. Prove census sensitivity directly: single-quoted `<script src='...'>`, unquoted `<script src=...>`, uppercase `<SCRIPT SRC='...'>`, protocol-relative `//...`, and missing `integrity`/`crossorigin` fail the census.
        3. Parse every template file individually in `TEMPLATES_DIR.rglob("*.html")` and assert external URL union == `set(PINNED_SCRIPTS)`.
        4. Assert across all rendered page classes: `/login/` (`{htmx}`, no `#grid-view-config`), chart-bearing `/` + `/agents/hierarchy/` (`{htmx, echarts}` pinned, CSP matches, `chartsCdn == echarts` backed by a pinned `<script>` on the same page, all other bundle URLs same-origin), and chart-less empty `/` + `/agents/` (`{htmx}`, `chartsCdn == ""`, all other bundle URLs same-origin).
        5. Directly test `pin_script_integrity`: absent or unpinned single-quoted tag clears `chartsCdn` to `""`, pinned tag retains `chartsCdn`, and `\u003c`/`\u003e`/`\u0026` XSS escaping is preserved.
        6. Polish live smoke check (in private `mktemp -d`, removed afterward): feed actual rendered Forge HTML (`/`, empty `/`, `/agents/`, `/agents/hierarchy/`) into shipped `gridviewspec.min.js` under Node and confirm `externalAppended == []` for both `ensureCharts()` and `boot()`, including SRI-blocked `window.echarts`.
      - Consequence for U2-014 & #437: U2-014 is fully closable in F-003 handoff once polish, `run_tests`, and `integration_review` pass; #437 remains only an optional upstream enhancement for `grid-view-spec`, not an open U2-014 defect. Update `docs/architecture/forge-service.md:37,40-41` to remove the obsolete unpinned-tag caveat and state the closed `pin_script_integrity` + `#grid-view-config` invariant.

      3. F003-INT-03 (Doc & fixture accuracy) — ALL 4 ITEMS CONFIRMED AGAINST LIVE SOURCE:
      - `docs/reference/operator-auth.md:212`: `Core is_token_revoked` (`packages/core/src/contextunity/core/security/backend_resolver.py:123-131`, `RedisConfig.validate_url`) skips the lookup in `local_mode` when `REDIS_ENABLED=false` OR `REDIS_URL` is empty; outside `local_mode`, either fails closed. Update line 212 to match.
      - `docs/architecture/security-model.md:73-80`: table heading declares **three auth paths**; remove the separate 4th Forge row and fold `resolve_context_token_from_bearer` (noting project binding + revocation) under **Verified caller token**.
      - `services/forge/tests/conftest.py:73` (and `services/forge/tests/AGENTS.md:21-23`): tighten `if not url.startswith("redis://localhost:6379"):` to exact equality against `RedisConfig().url` (`"redis://localhost:6379/0"`). Verified all existing Forge tests calling `redis.asyncio.from_url` use `redis://localhost:6379/0` (`test_app.py:35` mocks `register_service`). Fold 1 prefix-collision URL row (e.g. `redis://localhost:63790/0` or `redis://localhost:6379/1`) into `test_forge_auth_hardening.py` to prove the exact guard. `services/forge/tests/AGENTS.md:21-23` ("It serves only the default Redis URL.") then matches code verbatim with zero edit needed.
      - `docs/runbooks/view-operations.md:29-30`: `services/forge/src/contextunity/forge/auth/login.py:82-98` returns `Access token is required.` for blank/whitespace input and `Invalid or insufficient access token.` for every non-empty rejected token. Update lines 29-30 to state both.

      4. Active-Run Overlap Check, Exact Polish File List & Net Line Ceiling:
      - Overlap check (`acdd_state(action="list", status="active")`): 4 active runs (`wave0-f003`; `wave0-s003` -> `services/shield/**` + `shield.proto`; `wave0-b001` -> `services/brain/**` + `packages/cli/**`; `wave0-p310` -> `packages/django/**`). Zero other active runs reserve any path below.
      - Pre-polish coordinator spec sync (1 already-touched file):
        * `docs/specs/forge/F-003-forge-auth-cli-json-and-prefs-hardening.md` (+1 line in `owners:` for `services/forge/src/contextunity/forge/__main__.py`), then `acdd sync --run wave0-f003`.
      - Exact polish file list (9 files — 5 in `services/forge`, 4 already-touched docs):
        1. `services/forge/src/contextunity/forge/__main__.py` (~+4..+8 net LOC)
        2. `services/forge/src/contextunity/forge/auth/web_security.py` (~+35..+45 net LOC)
        3. `services/forge/tests/conftest.py` (~+1..+2 net LOC)
        4. `services/forge/tests/test_forge_cli_json.py` (~+25..+35 net LOC)
        5. `services/forge/tests/test_forge_auth_hardening.py` (~+45..+65 net LOC)
        6. `docs/architecture/forge-service.md` (~+1..+3 net LOC)
        7. `docs/reference/operator-auth.md` (~+1 net LOC)
        8. `docs/architecture/security-model.md` (~-1..0 net LOC)
        9. `docs/runbooks/view-operations.md` (~+1 net LOC)
      - Boundary note on `docs/runbooks/brain-diagnostics.md:87-94`: NOT previously touched in `wave0-f003`, already inside `polish`'s `docs/**` scope, zero active-run overlap, and hardcodes the 7-command list claiming any other argument starts HTTP. Fixing `__main__.py` makes line 92 factually stale (+0..+2 net LOC to add `debug-cases`). Coordinator should either authorize that 1-line sync inside polish (recommended to prevent a round-2 `docs/AGENTS.md` rejection on `integration_review`) or explicitly hold it out per the already-touched-docs constraint.
      - Untouched / not admitted: `services/forge/tests/test_app.py`, `services/forge/src/contextunity/forge/dashboard/render.py`, `services/forge/tests/AGENTS.md`, `services/forge/tests/dashboard/test_dashboard_grid_render_host.py`, `pyproject.toml`, `uv.lock`, `.acdd/lint/**`, `grid_view_spec`, `docs/specs/audit/AUD-002-codebase-deep-audit.md` (status flips remain in `handoff`).
      - Net line ceiling for `polish`: <= 180 net LOC total (<= 60 net production LOC across `__main__.py` and `web_security.py`). Verify with `ruff`, `basedpyright --warnings`, full `pytest services/forge/tests` (including `test_dashboard_grid_render_host.py` and `test_app.py`), architecture conformance tests, builder self-mutation checks, live shipped-bundle Node + CLI smoke probes, `acdd lint` (`--db /tmp/acdd-wave0-f003.sqlite`), `acdd docs check`, and `acdd validate`.
    - '@all Ruling 493 is adopted. F-003 owners now include services/forge __main__.py (spec sync). The one-line debug-cases addition in docs/runbooks/brain-diagnostics.md is authorized for polish. Ceiling 180 net LOC, at most 60 production. This supersedes deferral 436; 437 stays only as an optional upstream improvement.'
    deferred_findings:
    - 'Suggested owner: F-001 (next Forge task that owns __main__.py). From finding #340: services/forge/src/contextunity/forge/__main__.py _CLI_SUBCOMMANDS omits debug-cases, so `contextunity-forge debug-cases` starts the HTTP server instead of the Typer command. Fix: add debug-cases, or derive the set from the registered Typer commands, and update the subcommand list in docs/runbooks/brain-diagnostics.md.'
    - 'Suggested owner: grid-view-spec package, then P-204 (GridView protocol alignment) for the dependency update. grid_view_spec 2.3.0 static/grid_view_spec/gridviewspec.js loadScript() creates the ECharts script tag (chartsCdn, line 8668) without integrity or crossorigin. Forge pins server-rendered tags, and its CSP limits this tag to the catalog URL, but the browser does not verify the content. Fix: accept an integrity value in GridViewHostConfig and set it in loadScript. Documented in docs/architecture/forge-service.md.'
  metrics_summary:
    decisions_count: 16
    deferred_findings_count: 2
    failed_traces: 7
    passed_traces: 38
    schema_version: 1
    task_receipts_count: 3
    tasks_cancelled: 0
    tasks_completed: 3
    tasks_total: 3
    total_claims: 50
    total_review_cycles: 4
    total_traces: 45
---

# F-003: Forge Auth Revocation, Raw CLI JSON Output, Prefs Rollback, and Honest Charts

## Outcome and Purpose

Close four Forge-owned security, correctness, and data-honesty defects surfaced by `AUD-002`
(`U2-008`, `U2-014`, `U2-050`, `U2-077`) and address the Forge chart-projection side of
cross-package `U2-076` (which remains `planned` in `AUD-002` until Brain supplies status-grouped
aggregates) in a strictly `services/forge/**`-owned, Wave-0-parallel hardening milestone
(`F-002` is already archived as web-surface hardening).

## Quantified Baseline and Target

- Live audit lint hits in `services/forge`: `AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER` (`3` -> `0`),
  `AUDIT-CLI-NO-RICH-CONSOLE-PRINT-JSON-DUMPS` (`7` -> `0`), `AUDIT-FORGE-CHART-NO-HARDCODED-ZERO-OUTCOMES` (`2` -> `0`).
- Open `AUD-002` active findings closed: **4** (`U2-008`, `U2-014`, `U2-050`, `U2-077`) + Forge-side
  closure of cross-package `U2-076`.
- Strictly disjoint per-task test scopes allow concurrent execution with zero same-wave collisions.

## Governing Decisions

| Decision | Constraint for this specification |
| --- | --- |
| Strictly Forge-owned (`Wave 0 parallel-safe`) | `F-003` touches only `services/forge/**` and has zero `owners:` overlap with `P-309`, `P-001`, `R-103`, `P-004`, or `P-310`. |
| Disjoint task test scopes | Each of the three tasks owns explicit test files rather than broad `services/forge/tests/`, keeping sibling tasks collision-free. |
| Chart honesty (`context_types.py` admitted) | `ChartDataPayload` in `dashboard/context_types.py` is admitted alongside `builders.py` so Forge stops fabricating `failed=[0]`/`running=[0]` without breaking strict typing. |

---

## Tasks in this specification

### task: forge-http-auth-revocation-and-sri

```yaml
task_ref: forge-http-auth-revocation-and-sri
target: Route all Forge HTTP authentication through one async verifier enforcing Redis revocation, project binding, and exact token matching, and add SRI/local asset pinning for dashboard templates (AUD-002 U2-008, U2-014)
scope:
- services/forge/src/contextunity/forge/auth/
- services/forge/src/contextunity/forge/dashboard/render.py
- services/forge/src/contextunity/forge/dashboard/templates/base.html
- services/forge/src/contextunity/forge/dashboard/templates/dashboard/grid_templates/agent_hierarchy_body.html
- services/forge/tests/test_forge_auth_login.py
- services/forge/tests/test_forge_auth_hardening.py
- services/forge/tests/conftest.py
- services/forge/tests/dashboard/test_dashboard_grid_prefs.py
tags:
- default
invariants:
- INV-FORGE-SINGLE-ASYNC-AUTH-VERIFIER
- INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT
acceptance_criteria:
- GIVEN revoked tokens, bearer substitution on X-Context-Token, or template script tags WHEN verified THEN Forge rejects revoked/substituted credentials via the single async verifier (0 hits on AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER) and templates include no unpinned external scripts without SRI.
contract_revision: 1
status: completed
receipt:
  run_id: F-003-20270101223053-3510643-1
  node_cursor: root:forge-http-auth-revocation-and-sri.deliver
  gate_id: deliver
  worker_id: f003-auth-deliver-1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 0f09651010eb3081a31769be18116921e7ecb67d
  committed_oid: afa8956888d618c206f5b9b37f9dd21abd9745d2
  accepted_at: 2027-01-02T00:23:58.000Z
  rollup:
    verified_invariants:
      applicable:
      - INV-FORGE-SINGLE-ASYNC-AUTH-VERIFIER
      - INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT
      verified: []
```

### task: forge-cli-raw-json-output

```yaml
task_ref: forge-cli-raw-json-output
target: Replace Rich console.print(json.dumps(...)) across all 6 Forge CLI modules (traces, status, memory, fault_spool, conversations, debug_case) with raw stdout JSON serialization that preserves markup-like text and long strings (AUD-002 U2-077)
scope:
- services/forge/src/contextunity/forge/cli/
- services/forge/tests/test_forge_cli_json.py
- services/forge/tests/test_service_health_status.py
tags:
- default
invariants:
- INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT
acceptance_criteria:
- GIVEN all 6 Forge CLI commands emitting --json with long strings (>120 chars) and Rich markup substrings ([bold]x[/bold]) WHEN captured on stdout THEN json.loads succeeds with exact round-tripped strings and AUDIT-CLI-NO-RICH-CONSOLE-PRINT-JSON-DUMPS drops to 0 hits.
contract_revision: 1
status: completed
receipt:
  run_id: F-003-20270101223053-3510643-1
  node_cursor: root:forge-cli-raw-json-output.deliver
  gate_id: deliver
  worker_id: f003-cli-deliver-1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 013d0899f242e0d00818ccae40f8122cd7774207
  committed_oid: fcd7d3c5f856f9819633ad9be37b66f5432302ca
  accepted_at: 2027-01-01T23:43:11.600Z
  rollup:
    verified_invariants:
      applicable:
      - INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT
      verified: []
    review_summary: Deliver forge-cli-raw-json-output
```

### task: forge-prefs-rollback-and-honest-charts

```yaml
task_ref: forge-prefs-rollback-and-honest-charts
target: Roll back failed SqlitePrefs.save() commits before releasing the shared SQLite lock and remove fabricated completed/failed=0/running=0 series from ChartDataPayload and /api/chart-data/ (AUD-002 U2-050; Forge side of cross-package U2-076)
scope:
- services/forge/src/contextunity/forge/dashboard/context_types.py
- services/forge/src/contextunity/forge/dashboard/host.py
- services/forge/src/contextunity/forge/dashboard/render.py
- services/forge/src/contextunity/forge/dashboard/pages/builders.py
- services/forge/src/contextunity/forge/dashboard/routes.py
- services/forge/tests/dashboard/test_dashboard_grid_prefs.py
- services/forge/tests/dashboard/test_dashboard_routes.py
- services/forge/tests/dashboard/test_prefs_and_charts_honesty.py
depends_on:
- forge-http-auth-revocation-and-sri
tags:
- default
invariants:
- INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT
- INV-FORGE-PREFS-TRANSACTION-ISOLATION
acceptance_criteria:
- GIVEN a simulated SQLITE_BUSY commit failure followed by a valid save AND /api/chart-data/ buckets WHEN tested THEN the failed preference write is rolled back and absent on reopen, ChartDataPayload and chart payloads emit honest measured totals without fabricated zeros, and AUDIT-FORGE-CHART-NO-HARDCODED-ZERO-OUTCOMES drops to 0 hits.
contract_revision: 1
status: completed
receipt:
  run_id: F-003-20270101223053-3510643-1
  node_cursor: root:forge-prefs-rollback-and-honest-charts.deliver
  gate_id: deliver
  worker_id: f003-prefs-deliver-1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: bd70db3a00da2c9c7603064b11084b7b2948b40f
  committed_oid: c4fbccf135bcdb07969dcc5efbbe65667a569773
  accepted_at: 2027-01-02T01:49:11.620Z
  rollup:
    verified_invariants:
      applicable:
      - INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT
      - INV-FORGE-PREFS-TRANSACTION-ISOLATION
      verified: []
```
