# Skill routing compatibility index (ContextUnity)

This is a human/legacy index, not a mandatory agent read. The main
`contextunity-acdd/SKILL.md` dispatches lifecycle references directly.
Never preload `testing`, `review`, or `handoff`; load them only at their named
lifecycle state. Choose one primary procedure and at most two domain supports.

## Primary procedures

| Trigger | Primary |
|---|---|
| New feature/product flow | [acdd.md](acdd.md) |
| Bug, traceback, regression | generic plugin `diagnose`; optional [diagnosis.md](diagnosis.md) |
| Types, JSON/gRPC, SDK, config/manifest | [contract-boundaries.md](contract-boundaries.md) |
| Architecture, control-plane, persistence, async lifecycle, module split/imports | [architecture-review.md](architecture-review.md) |
| Red-Green-Refactor for an already-defined contract | generic plugin `tdd` |

## Domain supports

| Trigger | Support |
|---|---|
| Authz, Shield, hard security contours | [security.md](security.md) |
| Architecture risk when ACDD/contract work is primary | [architecture-review.md](architecture-review.md) |
| Compose/Docker | [operations-docker.md](operations-docker.md) |
| Forge `_doc` operation | [operations-forge.md](operations-forge.md) |
| Queues/supervisor | [concurrency-and-queues.md](concurrency-and-queues.md) |
| Docs/API map/docstrings | [documentation.md](documentation.md) |
| Dual-repo commits | [commit-workflow.md](commit-workflow.md) |
| Planner memory/sync | Planner `mempalace` |
| Linear | Planner `linear` |

## Domain workflows

Load one only when its product seam is in scope:

- `workflows/brain-sdk.md`
- `workflows/commerce-gardener.md`
- `workflows/commerce-image-pipeline.md`
- `workflows/integrate-supplier.md`
- `workflows/connect-project-to-router.md`
- `workflows/llm-context.md`

Legacy skills under `contextunity/.agents/skills/` are compatibility redirects
to these references. They contain no independent procedure or gate definition.
