# Parity Audit: cu → contextunity

Document records gaps and parity status between `cu` and `contextunity` after migration. Updated as fixes are applied.

## Summary

| Area | Status | Notes |
|------|--------|------|
| Router REST API (allowed_tools/denied_tools) | **GAP** | P0 – contextunity missing; cu has it |
| Scripts paths | **OK** | infrastructure/scripts use `services/` and PROJECTS_ROOT |
| Deploy + scripts layout | **OK** | Merged into `infrastructure/deploy` and `infrastructure/scripts` |
| tests/*.md | **OK** | Security-fix markdown present in tests and service docs |
| plans/net | **OK** | In sync |
| plans (other) | **OK** | contextunity has plans structure; key docs present |
| Service code | **PARTIAL** | Base migration done; critical code diffs must be closed |

## Critical Gaps (P0)

### 1. contextunity.router REST API – allowed_tools / denied_tools

- **Source (cu):** `contextunity.router/src/contextunity.router/api/dispatcher.py` – `DispatcherRequest` has `allowed_tools`, `denied_tools`; both passed to `invoke_dispatcher` and `stream_dispatcher`.
- **Target (contextunity):** `services/router/src/contextunity.router/api/dispatcher.py` – fields and pass-through missing.
- **Action:** Add fields to `DispatcherRequest` and pass to `invoke_dispatcher`/`stream_dispatcher`.
- **Reference:** `docs/router/src/content/docs/guides/security.md` (section “Dispatcher REST API: allowed_tools / denied_tools”).

## High-Priority Gaps

### 2. Scripts – service and project paths

- **Current:** `start_contextunity_services.sh`, `project_start_template.sh` use `$CU_ROOT/contextunity.brain`, `$CU_ROOT/contextunity.router`, `$CU_ROOT/projects/$PROJECT`.
- **Target:** Use `$REPO_ROOT/services/brain`, etc.; project dir configurable (e.g. `$PROJECTS_ROOT` or env).
- **Action:** After moving to `infrastructure/`, update all `cd` and path references.

### 3. tests markdown

- **Current:** Test reports and fix docs were consolidated; Dispatcher REST API security is documented in `docs/router/` security guide.
- **Action:** Keep service-specific details in `services/router/contextunity.router-fulldoc.md` and `docs/router/`.

## Medium / Low

- **Plans archive:** Some cu/plans/archive files may differ; compare if needed.
- **Service-level docs:** Redistribute cu/tests/*.md into appropriate `services/<svc>/<svc>-fulldoc.md` where relevant.

## Resolved (after fixes)

- **Router REST API** — `allowed_tools`/`denied_tools` added to `DispatcherRequest` and passed to invoke/stream in `services/router/src/contextunity.router/api/dispatcher.py`.
- **Scripts paths** — `infrastructure/scripts/` use `$CU_ROOT/services/<name>` and `PROJECTS_ROOT` for project dir.
- **Deploy + scripts** — Merged into `infrastructure/deploy` and `infrastructure/scripts`; old `deploy/` and `scripts/` removed.
- **tests markdown** — Dispatcher REST API security documented in `docs/router/` security guide; legacy test reports removed; integration tests in `tests/integration/`.
