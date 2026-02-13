# contextunity plans

canonical execution source: `plans/execution_master_plan.md`

## structure

all service plans live in `plans/<service>/` with a unified layout:

- `readme.md` — service plan index (active, done, next)
- `done/` — completed plans moved out of active queue
- `*.md` in root of service folder — active or planned work

global/umbrella plans stay in `plans/*.md` and historical material stays in `plans/archive/`.

## service indexes

| service | plan index |
|---|---|
| contextbrain | `plans/brain/readme.md` |
| contextcommerce | `plans/commerce/readme.md` |
| contextcore | `plans/core/readme.md` |
| contextrouter | `plans/router/readme.md` |
| contextworker | `plans/worker/readme.md` |
| contextshield | `plans/shield/readme.md` |
| contextspatial | `plans/spatial/readme.md` |
| contextstudio | `plans/studio/readme.md` |
| contextview | `plans/view/readme.md` |
| contextzero | `plans/zero/readme.md` |
| contextnet | `plans/net/readme.md` |

## completion policy

move a plan to `plans/<service>/done/` only when:

1. the implementation described by the plan is complete in code,
2. follow-up tasks are tracked in another active plan (if any),
3. references from indexes/docs are updated.

if a plan is superseded (not completed), move it to `plans/archive/` instead.

## cross-doc alignment

- docs root: `docs/readme.md`
- doc alignment checklist: `docs/documentation_alignment.md`
- alignment matrix: `plans/documentation_alignment_matrix.md`

all status statements in docs should link back to either a service plan index or `execution_master_plan.md`.