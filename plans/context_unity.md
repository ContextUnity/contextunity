# contextunity planning principles

## purpose

This file defines repository-level planning rules for ContextUnity.

## language and scope

- All `contextunity` documentation and plans must be in English.
- Service plans must be project-agnostic.
- Project-specific planning must live in `cu-projects/<project>/`.

## structure

- `plans/<service>/readme.md`: service plan index
- `plans/<service>/*.md`: active service-agnostic plans
- `plans/<service>/done/*.md`: completed plans
- `plans/archive/*.md`: historical plans

## separation of concerns

Service plans may define:

- interfaces
- contracts
- security boundaries
- observability requirements

Service plans may not define:

- tenant-specific business workflows
- customer names
- project-specific content taxonomy or policies

## governance

- `plans/execution_master_plan.md` is the canonical execution tracker.
- Each service `readme.md` must reflect active and done state.
- Cross-service documents must link to service plans, not project plans.
