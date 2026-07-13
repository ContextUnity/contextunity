# Workflow: ACDD Feature Development (`/acdd`)

Use when **starting a new feature**, **changing a product/logical flow**, or **shaping a planner task** that will be implemented in `contextunity`.

## Prerequisites

1. Read methodology: [docs/testing/acdd_methodology.md](../../docs/testing/acdd_methodology.md)
2. Activate skill: [`.agents/skills/acdd-feature-development/SKILL.md`](../skills/acdd-feature-development/SKILL.md)
3. DoD authority: [planner/roadmap/TASK_DEFINITION_OF_DONE.md](../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md)
4. Tier rules: package/service `AGENTS.md` for the area you touch

## Steps

### 1. Coverage analysis (current code)

Before designing greenfield surfaces:

- Map existing **gRPC / CLI / MCP / graph / Worker** callers for the feature area
- List existing tests (unit, inproc, prod-like Postgres) and fail-path gaps
- Record **exists vs missing** in the planner task or `.agents/agent-run.md`

Prefer extend-in-place over a second parallel API.

### 2. Golden scenario + contract

- Write the verifiable success path and gate-off / fail-closed outcomes
- Lock types, permissions, failure modes, side effects

### 3. Interface (multi-surface)

| Surface | Default |
|---------|---------|
| gRPC / SDK | Service platform path |
| CLI | Operator / PATH L inspectability when non-trivial |
| MCP | **As needed** (Forge/admin/docs consumers) — not every internal RPC |
| Graph / workflow | When execution is graph- or job-driven |

Name runtime caller + config resolve.

### 4. Implement with TDD

- Skill: `tdd`
- Production call path + fail-closed tests
- Full gate / lanes: skill `test-suite` (`./scripts/hooks/pre-push`) when claiming done

### 5. Docs + planner sync

- Human contract / operator strings for shipped surfaces
- Docstrings for public code; documentation-standard workflow only for bulk doc campaigns
- Update planner task DoD; leave `status: todo` if architecture DoD fails

### 6. Verify before completion

```bash
# from contextunity/
uv run ruff check .
uv run --all-packages pytest tests/test_architecture_conformance.py -q --tb=line
# area tests + full gate when claiming done:
./scripts/hooks/pre-push
```

Optional handoff: `/verification-before-completion`.

## Anti-patterns

- Schema or pure helper only → mark done
- Skip coverage analysis → invent duplicate CLI/MCP
- MCP for every Brain storage RPC with no consumer
- “Docs later” while claiming agent/operator usable
