# ContextUnity — Agent Instructions

Planning, roadmap, and portfolio-state requests load global `planner`, then
[`.agents/skills/planner/ADDON.md`](.agents/skills/planner/ADDON.md). Linear is
enabled only through this repository add-on.

## Repository authority

- Obtain explicit user approval before `git commit`, `git push`,
  `git checkout <file>`, or `git restore`.
- Apply [`../planner/contextunity/roadmap/TASK_DEFINITION_OF_DONE.md`](../planner/contextunity/roadmap/TASK_DEFINITION_OF_DONE.md)
  and [docs/architecture/code-quality.md](docs/architecture/code-quality.md).
  A completion claim requires a production caller, runtime gate, config
  resolution, fail-closed boundaries, and fail-path tests.
- Load the `AGENTS.md` owned by every package/service being edited.
- Use `../planner/` for roadmap scope, task state, evidence, and blockers. Use
  live code, contracts, and tests for runtime truth.
- Update relevant docs with behavior, API, type, config, or workflow changes.

## Test invocation (always)

Default mode — **narrow, quiet, failure-visible** (fewer tokens, still catches
errors). Do not invent louder/wider commands for orientation.

```bash
# from contextunity/ git root; replace <target> with nodeid → file → dir
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest <target> -q --tb=line
```

Rules:

1. Prefer the **smallest** target that can fail the change (one nodeid, then
   file, then module/component). Do not start with the whole monorepo.
2. Always `-q --tb=line` first. **Forbidden by default:** `-v` / `-vv` / `-s`,
   full-suite browsing, pasting entire green logs into the chat.
3. On failure only, escalate once:
   `… pytest <same> --lf -q --tb=short` (then fix; do not keep re-running `-vv`).
4. Ladder and when to widen:
   [`.agents/skills/contextunity-acdd/references/testing.md`](.agents/skills/contextunity-acdd/references/testing.md).
5. Exact pre-push / live Postgres: `./scripts/hooks/pre-push` (or
   `CU_REQUIRE_LIVE=1 …`) as a **heavy** command — outside lean-ctx’s default
   shell timeout; poll every 60–120s. Inner `pytest passed` ≠ gate green.
6. Wrong cwd / missing `UV_CACHE_DIR` / missing `--all-packages` is a bad run —
   fix the command, do not “retry louder”.

## Development workflow

Method: [`acdd/AGENTS.md`](../acdd/AGENTS.md).
ContextUnity procedure: [`contextunity-acdd`](.agents/skills/contextunity-acdd/SKILL.md)
(pre-code evidence, testing, review, indexing, handoff).

`review/v1` — open [`.acdd/review.yaml`](.acdd/review.yaml) first (do not search
the repo for how to run Pi). Write `.acdd/artifacts/pi-review-request.json`, run
that adapter `argv` from this git root **outside** the lean-ctx default shell
timeout (native Shell / explicit `timeout_ms`; always `--no-wait`), poll
`status` every 60–120s until terminal, verify status artifacts, then register
with `acdd review`. Details:
[`references/review.md`](.agents/skills/contextunity-acdd/references/review.md).
Do not require one Pi scope that also covers `../planner/` — that is
`contract-verify` on the Planner side. Build write-set checks use this repo's
git dirty paths under declared Inputs.

Planner status and gates follow the workspace Planner routine. Do not broad-grep
Planner for orientation. Never mine or sync ContextUnity source/docs into
MemPalace; Planner-only corpus sync uses the Planner `mempalace` skill.

Keep ordinary implementation and verification in the primary session. When
staging or committing is explicitly authorized, load the shared
`commit-workflow` skill. Load `close-review-findings` before fixing a defect or
closing review findings, then load
`.agents/skills/close-review-findings/ADDON.md`. Load `agent-instructions`
before changing agent guidance.
Repository-specific additions belong in `.agents/skills/<skill>/ADDON.md`; they
must extend, not shadow, the global base skill.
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
