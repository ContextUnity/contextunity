# ContextUnity — Agent Instructions

## Repository authority

- Obtain explicit user approval before `git commit`, `git push`,
  `git checkout <file>`, or `git restore`.
- Apply [`../planner/roadmap/TASK_DEFINITION_OF_DONE.md`](../planner/roadmap/TASK_DEFINITION_OF_DONE.md)
  and [docs/architecture/code-quality.md](docs/architecture/code-quality.md).
  A completion claim requires a production caller, runtime gate, config
  resolution, fail-closed boundaries, and fail-path tests.
- Load the `AGENTS.md` owned by every package/service being edited.
- Use `../planner/` for roadmap scope, task state, evidence, and blockers. Use
  live code, contracts, and tests for runtime truth.
- Update relevant docs with behavior, API, type, config, or workflow changes.

## Development workflow

Use [`acdd-workflow`](../plugins/acdd-workflow/skills/acdd-workflow/SKILL.md)
with [the workspace binding](../.agents/acdd/binding.yaml). The
[`contextunity-acdd`](.agents/skills/contextunity-acdd/SKILL.md) adapter owns
pre-code evidence, testing, review, indexing, and handoff procedures.

Planner status and gates follow the workspace Planner routine. Do not broad-grep
Planner for orientation. Never mine or sync ContextUnity source/docs into
MemPalace; Planner-only corpus sync uses the Planner `mempalace` skill.

Keep ordinary implementation and verification in the primary session. Use
`pi-review-agents` only after the applicable local review and release gates
stabilize. When staging or committing is explicitly authorized, use
[`.agents/skills/commit-workflow/SKILL.md`](.agents/skills/commit-workflow/SKILL.md).
Run `./scripts/collect-llm-context.sh` after code/docs stabilize and before final
handoff.

## Contract invariants

- Services import shared JSON/gRPC types from `contextunity.core.types` or
  `contextunity.core.sdk.types`. Follow
  [docs/architecture/type-boundaries.md](docs/architecture/type-boundaries.md)
  and the ContextUnity adapter's `contract-boundaries.md` reference for
  payload/typing seams.
- Use `contextunity.core.narrowing` for bare-object narrowing and
  `contextunity.core.sdk.payload` for L3 payload keys. Run the runtime boundary
  guards in type-boundaries §8.1 after typing/security refactors.
- In Shield mode, Router prompt reads use attenuated node tokens. Bootstrap
  writes require `shield:secrets:write`; prompt reads require
  `shield:secrets:read` plus Shield-side project, node, and tenant checks.
