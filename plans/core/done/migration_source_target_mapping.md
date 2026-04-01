# Migration source → target mapping

Canonical mapping from `cu` (and related repos) to `contextunity` and `cu-projects`. Use for parity checks and migration runs.

## Services (cu → contextunity)

| cu (root) | contextunity |
|-----------|--------------|
| `contextcore/` | `services/contextcore/` |
| `contextbrain/` | `services/contextbrain/` |
| `contextrouter/` | `services/contextrouter/` |
| `contextworker/` | `services/contextworker/` |
| `contextcommerce/` | `services/contextcommerce/` |
| `contextview/` | `services/contextview/` |
| `contextshield/` | `services/contextshield/` |
| `contextspatial/` | `services/contextspatial/` |
| `contextworkshop/` | `services/contextworkshop/` |
| `contextzero/` | `services/contextzero/` (stub in cu) |

## Docs and plans

| cu | contextunity |
|----|--------------|
| `cu/docs/` (Astro/sites) | `docs/` (sites in docs/core, docs/router, …; ecosystem .md at docs/*.md) |
| `cu/plans/` | `plans/` (same layout: net/, commerce/, router/, brain/, etc.). All plans at repo root; none under services/. |
| `cu/plans/net/*.md` | `plans/net/*.md` |
| `cu/tests/*.md` | Split: router/brain/core technical notes into `services/<name>/<name>-fulldoc.md`, deployment/architecture → `docs/`, phase reports → `tests/`. Service-level reference stays in `services/<name>/<name>-fulldoc.md` (do not move to root). |

## Infrastructure

| cu / contextunity (old) | contextunity (new) |
|-------------------------|--------------------|
| `cu/scripts/` | `infrastructure/scripts/` |
| `cu/deploy/` or `contextunity/deploy/` | `infrastructure/deploy/` |

Paths inside scripts: `$CU_ROOT` = repo root; services under `$CU_ROOT/services/<name>`; projects under `$PROJECTS_ROOT` (default `$CU_ROOT/projects`, can point to cu-projects).

## Projects (cu → cu-projects)

| cu | cu-projects |
|----|-------------|
| `cu/projects/traverse/` | `cu-projects/traverse/` |
| `cu/projects/pinkpony/` | `cu-projects/pinkpony/` |
| `cu/projects/contextmed_report_analyst/` | `cu-projects/contextmed/` or keep name |
| `cu/projects/command-pm/` | `cu-projects/command-pm/` |
| `cu/projects/second_brain/` | `cu-projects/second_brain/` |
| `cu/projects/values_in_action/` | `cu-projects/values_in_action/` |
| `cu/projects/ethical_stylist/` | `cu-projects/ethical_stylist/` |
| `cu/projects/medical_analyst/` | `cu-projects/medical_analyst/` |
| `cu/projects/contextzero/` | `cu-projects/contextzero/` |

(Adjust project names in cu-projects to match actual layout; full mirror = same names and content.)

## Tests

| Location | Purpose |
|----------|---------|
| `tests/phase1_*.py`, `phase2_*.py`, `phase3_*.py` | Legacy root tests (kept) |
| `tests/integration/` | Cross-service integration tests (token/trace, E2E flow) |
| `services/<svc>/tests/` | Unit and service-local tests (do not move to root) |
