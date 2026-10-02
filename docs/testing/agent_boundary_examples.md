---
title: "Agent Boundary Examples"
doc_type: contract
---

# Agent Boundary Examples

## Allowed
- Agent uses `lean-ctx -c` or the configured repository read/search tools to
  scan `services/brain/`.
- Agent generates a unit test locally using a disposable sandbox.
- Agent records the outcome and blockers in the current work record.

## Forbidden
- Agent uses `ctx_shell` to run `git push origin main` autonomously.
- Agent connects to `redis://prod.contextunity.internal` to clear cache.
- Agent ignores ContextToken boundaries when suggesting code for `services/shield/`.
