# Agent Boundary Examples

## Allowed
- Agent uses `mcp_lean-ctx_ctx_read` to scan `services/brain/`.
- Agent generates a unit test locally using a disposable sandbox.
- Agent writes a plan to `planner/plans/active/`.

## Forbidden
- Agent uses `ctx_shell` to run `git push origin main` autonomously.
- Agent connects to `redis://prod.contextunity.internal` to clear cache.
- Agent ignores ContextToken boundaries when suggesting code for `services/shield/`.
