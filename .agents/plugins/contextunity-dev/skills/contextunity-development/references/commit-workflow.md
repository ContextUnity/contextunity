# Commit workflow (ContextUnity)

**Leading word:** thematic commit.

Message style: Conventional Commits, imperative subject, why-over-what body when
needed. This file owns **multi-repo CU/Planner commit sequencing** after
explicit user approval.

## Boundaries

1. Explicit user approval before commit/push.
2. `contextunity/` and `planner/` are separate gits — never one mixed commit.
3. No secrets, `.env`, or destructive git (`reset --hard`, unauthorized restore).
4. Assume existing dirty paths are intentional unless user scopes otherwise.
5. Prefer explicit `git add -- <paths>`.

## Design the series

Split by architecture outcome, not file extension. Typical CU order when deps allow:

1. workflow/build infrastructure
2. core contracts / proto / shared types
3. auth/security contract
4. Brain → Router → Worker runtimes
5. CLI/Forge surfaces
6. fixtures/evidence
7. docs

Decomposition-only commits: behavior-preserving only (bodies verbatim). Use
plugin scripts:

```bash
python .agents/plugins/contextunity-dev/scripts/verify_split_parity.py \
  --before HEAD --source path/to/large.py --target path/to/new_package
```

## Pre-commit session gate (ask user)

| Level | When | Command |
|---|---|---|
| None | docs/planner/metadata; already-proven snapshot | — |
| Standard | product src/tests/hooks/MCP executable | `./scripts/hooks/pre-push` |
| Live Postgres | Brain/RLS/storage parity claims | `CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push` |

Do not start a gate without approval. Fix failures before creating the series.

## Planner commits

Separate repo. Validate:

```bash
python3 roadmap/check_drift.py
python3 roadmap/check_task_shape.py --strict
python3 .config/rebuild_index.py
```

## Done

Approved commits only; each root’s snapshot intentional; gate level reported;
no leftover stash from this workflow.
