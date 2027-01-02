---
id: F-003
title: "Forge Auth Revocation, Raw CLI JSON Output, Prefs Rollback, and Honest Charts"
spec: contract
doc_type: contract
status: planned
services:
  - forge
release: "0.6"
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
  - "INV-FORGE-SINGLE-ASYNC-AUTH-VERIFIER: Every Forge HTTP authentication path routes through one async verifier that checks Redis revocation (is_token_revoked), project binding, and the exact matched token string without sync non-revocation shortcuts."
  - "INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT: Forge CLI --json output emits raw unformatted JSON bytes without Rich markup or line folding, dashboard charts never fabricate zero failed/running series from unclassified totals, and third-party CDN assets carry SRI or are served locally."
  - "INV-FORGE-PREFS-TRANSACTION-ISOLATION: Failed SQLite preference commits roll back before releasing the connection lock so a failed write can never be committed by a subsequent save."
acceptance_criteria:
  - "AC-1: GIVEN a revoked Forge operator/session token or substituted X-Context-Token header WHEN presented to any Forge HTTP route THEN the single async verifier rejects it with 401 and AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER drops to 0 hits (AUD-002 U2-008)."
  - "AC-2: GIVEN any of the 6 Forge CLI commands invoked with --json on payloads containing Rich markup tokens ([bold]x[/bold]) and strings wider than console width WHEN stdout is parsed with json.loads THEN parsing succeeds losslessly with exact bytes and AUDIT-CLI-NO-RICH-CONSOLE-PRINT-JSON-DUMPS drops to 0 hits (AUD-002 U2-077)."
  - "AC-3: GIVEN a failed SqlitePrefs.save() commit (SQLITE_BUSY) followed by a second save on the shared connection WHEN the database is reopened THEN the failed write is rolled back and absent while only the second save is persisted (AUD-002 U2-050)."
  - "AC-4: GIVEN /api/chart-data/ with unclassified trace buckets and dashboard templates WHEN rendered THEN ChartDataPayload and /api/chart-data/ expose honest measured series without fabricated failed=0/running=0 appends (0 hits on AUDIT-FORGE-CHART-NO-HARDCODED-ZERO-OUTCOMES; addresses the Forge side of cross-package AUD-002 U2-076) and dashboard templates pin SRI/local assets without unpinned third-party scripts (AUD-002 U2-014)."
required_skills:
  - acdd
  - contract-planning
  - test-suite-rules
  - code-quality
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
target: "Route all Forge HTTP authentication through one async verifier enforcing Redis revocation, project binding, and exact token matching, and add SRI/local asset pinning for dashboard templates (AUD-002 U2-008, U2-014)"
contract_revision: 1
max_net_loc: 410
depends_on: []
tags: [default]
scope:
  - services/forge/src/contextunity/forge/auth/
  - services/forge/src/contextunity/forge/dashboard/render.py
  - services/forge/src/contextunity/forge/dashboard/templates/base.html
  - services/forge/src/contextunity/forge/dashboard/templates/dashboard/grid_templates/agent_hierarchy_body.html
  - services/forge/tests/test_forge_auth_login.py
  - services/forge/tests/test_forge_auth_hardening.py
  - services/forge/tests/conftest.py
  - services/forge/tests/dashboard/test_dashboard_grid_prefs.py
status: planned
invariants:
  - "INV-FORGE-SINGLE-ASYNC-AUTH-VERIFIER"
  - "INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT"
acceptance_criteria:
  - "GIVEN revoked tokens, bearer substitution on X-Context-Token, or template script tags WHEN verified THEN Forge rejects revoked/substituted credentials via the single async verifier (0 hits on AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER) and templates include no unpinned external scripts without SRI."
```

### task: forge-cli-raw-json-output

```yaml
task_ref: forge-cli-raw-json-output
target: "Replace Rich console.print(json.dumps(...)) across all 6 Forge CLI modules (traces, status, memory, fault_spool, conversations, debug_case) with raw stdout JSON serialization that preserves markup-like text and long strings (AUD-002 U2-077)"
contract_revision: 1
max_net_loc: 240
depends_on: []
tags: [default]
scope:
  - services/forge/src/contextunity/forge/cli/
  - services/forge/tests/test_forge_cli_json.py
  - services/forge/tests/test_service_health_status.py
status: planned
invariants:
  - "INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT"
acceptance_criteria:
  - "GIVEN all 6 Forge CLI commands emitting --json with long strings (>120 chars) and Rich markup substrings ([bold]x[/bold]) WHEN captured on stdout THEN json.loads succeeds with exact round-tripped strings and AUDIT-CLI-NO-RICH-CONSOLE-PRINT-JSON-DUMPS drops to 0 hits."
```

### task: forge-prefs-rollback-and-honest-charts

```yaml
task_ref: forge-prefs-rollback-and-honest-charts
target: "Roll back failed SqlitePrefs.save() commits before releasing the shared SQLite lock and remove fabricated completed/failed=0/running=0 series from ChartDataPayload and /api/chart-data/ (AUD-002 U2-050; Forge side of cross-package U2-076)"
contract_revision: 1
max_net_loc: 280
depends_on:
  - forge-http-auth-revocation-and-sri
tags: [default]
scope:
  - services/forge/src/contextunity/forge/dashboard/context_types.py
  - services/forge/src/contextunity/forge/dashboard/host.py
  - services/forge/src/contextunity/forge/dashboard/render.py
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py
  - services/forge/src/contextunity/forge/dashboard/routes.py
  - services/forge/tests/dashboard/test_dashboard_grid_prefs.py
  - services/forge/tests/dashboard/test_dashboard_routes.py
  - services/forge/tests/dashboard/test_prefs_and_charts_honesty.py
status: planned
invariants:
  - "INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT"
  - "INV-FORGE-PREFS-TRANSACTION-ISOLATION"
acceptance_criteria:
  - "GIVEN a simulated SQLITE_BUSY commit failure followed by a valid save AND /api/chart-data/ buckets WHEN tested THEN the failed preference write is rolled back and absent on reopen, ChartDataPayload and chart payloads emit honest measured totals without fabricated zeros, and AUDIT-FORGE-CHART-NO-HARDCODED-ZERO-OUTCOMES drops to 0 hits."
```
