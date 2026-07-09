# ContextUnity — Agent Instructions

## CRITICAL DIRECTIVE
**NEVER** `git commit`, `git push`, `git checkout <file>`, or `git restore` without explicit user approval.

## Orientation
- **Repo index**: `docs/repo_map.txt` (generated; verify in source). API signatures: `docs/reference/api/`.
- **Tier-specific rules**: read the `AGENTS.md` in the package or service you are editing (`packages/core/`, `services/*`, `extensions/*`).
- **Planner**: `../planner/` is the separate roadmap repo. Start from the roadmap and current reality docs, then phase `milestone.md`, then `plans/active/` when scoping work; use planner drift/term/index scripts before claiming a state change.
- **Skills**: use the matching skill from `.agents/skills/` when a task fits. Keep task notes in the current plan or in the conversation.
- **Docs Sync**: when code changes affect behavior, APIs, types, or workflow, update the relevant documentation in the same task instead of leaving stale docs behind.
- **Local / live test gates** (pre-push, `BRAIN_TEST_DSN`, compose Postgres): follow the **`tdd`** skill.

## Repo-Wide Invariants

1. **MemPalace Hygiene**: After file add/move/rename/delete → `python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py` + `mempalace_add_drawer` for new docs.
2. **MemPalace Diaries**: Always `agent_name="contextunity"` for diary read/write.
3. **Code Search**: Prefer `ast-grep` (`sg`) over regex for structural searches. Use `rg` for literal text only; use `ast-grep` when matching Python constructs, call sites, decorators, imports, classes, or control flow.
4. **Retrieval**: Query MemPalace first for architecture/design questions.
5. **Type & Contract Boundaries**: Before any typing, payload, JSON/gRPC seam, or `dict[str, object]` cleanup — read [docs/architecture/type-boundaries.md](docs/architecture/type-boundaries.md) and follow the **`contract-boundaries`** skill. Services import types from `contextunity.core.types` / `contextunity.core.sdk.types`; never redefine `JsonValue`, `ContextUnitPayload`, or parallel trees locally. For bare `object` narrowing use `contextunity.core.narrowing`; for L3 payload keys use `contextunity.core.sdk.payload` (§4.5). After typing/security refactors, run **runtime guards** in [type-boundaries.md §8.1](docs/architecture/type-boundaries.md) (`test_security`, `test_contract_boundaries`, `test_engine_imports`) — `basedpyright` alone misses metadata/tuple, `TYPE_CHECKING` `NameError`, and cross-module Pydantic `JsonValue` failures.
6. **Shield Prompt Contract**: In Shield mode, prompts are stored in Shield and read by Router through attenuated node tokens. Do not add per-prompt Shield scopes; use coarse `shield:secrets:write` for bootstrap writes and coarse `shield:secrets:read` plus Shield-side project/node/tenant checks for prompt reads.
7. **LLM Context Export**: Run `./scripts/collect-llm-context.sh` only near the end of the task, after code/docs changes are settled and before handoff or upload.

## Skill Routing Table

Before starting any significant task, choose at most **1 primary skill** and **0-2 supporting skills**:

| Trigger | Skill |
|---------|-------|
| Typing, JSON/gRPC payloads, boundary guards, `basedpyright` strict | **`contract-boundaries`** (primary) |
| New feature/platform behavior | `acdd-feature-development` |
| Bug/regression/performance | `diagnose` |
| Code implementation loop; pre-push / pytest gates; live Postgres (`BRAIN_TEST_DSN`, compose) | `tdd` |
| Run lint/pyright/conformance after boundary work | `type-validation` (supporting) |
| Security/auth/tokens/Shield | `security-implementation` |
| Permission denied / Shield mismatch | `security-debug-permission` |
| `.proto` changes | `proto-change` |
| Core SDK/config/errors | `core-contract-change` |
| Architecture/refactor/seams | `architecture-review` |
| File add/move/delete | `mempalace-files-changed` |
| Repo map regeneration | `repo-map` |
| API reference/docstring index regeneration | `griffe-api-docs` |

## Workflow Routing (Slash Commands)

| Command | Workflow |
|---------|----------|
| `/contract-boundaries` | [Type & Contract Boundaries](.agents/workflows/contract-boundaries.md) |
| `/documentation-standard` | [Documentation Standards](.agents/workflows/documentation-standard.md) |
| `/llm-context` | [LLM Context Collection](.agents/workflows/llm-context.md) |
| `/plan-to-issues` | [Promote plan → Linear issues](.agents/workflows/plan-to-issues.md) |
| `/contextunity-rescan-rule` | [Source Authority & Kickoff](.agents/workflows/contextunity-rescan-rule.md) |
| `/verification-before-completion` | [Agent Verification](.agents/workflows/verification-before-completion.md) |
| `/grill-with-docs` | [Grill Plan With Docs](.agents/workflows/grill-with-docs.md) |
| `/improve-codebase-architecture` | [Improve Architecture](.agents/workflows/improve-codebase-architecture.md) |
| `/prototype` | [Prototype & Sandbox](.agents/workflows/prototype.md) |
