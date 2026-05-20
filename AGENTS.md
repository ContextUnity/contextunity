# ContextUnity — Agent Instructions

## CRITICAL DIRECTIVE
**NEVER** `git commit`, `git push`, `git checkout <file>`, or `git restore` without explicit user approval.

## Repo Layout

| Tier | Path | Purpose |
|------|------|---------|
| **packages/** | `core` | Kernel: types, ContextUnit, gRPC, token signing, exceptions |
| **extensions/** | `commerce` | E-commerce PIM, harvester, product matching |
| **services/** | `brain` | Vector storage, knowledge graph, gRPC |
| | `router` | LangGraph agents, LLM routing, RAG, PII masking |
| | `worker` | Temporal/Huey workflows, agent registry |
| | `shield` | AI Firewall, compliance, policy engine |
| | `view` | Django admin UI, MCP server |
| **docs/** | | Architecture specs, ADRs, runbooks, policies |
| **website/** | | Public documentation site (Astro) |

## Always-On Invariants

1. **Session Tracking (`agent-run.md`)**: MANDATORY lifecycle for every session:
   - **Start**: Read `.agents/agent-run.md`. If `status: idle`, initialize it with your task. If `status: active`, resume the existing task.
   - **During**: Update `step` and `changes` as you progress.
   - **End**: Run the `handoff` skill, which resets agent-run.md to `status: idle`.
   Schema:
   ```yaml
   status: idle | active       # Session state
   task: "One-line goal"       # What you're doing
   skills: [skill-a, skill-b]  # Active skills (max 1 primary + 2 supporting)
   step: "Current step"        # What's happening now
   changes: [file1, file2]     # Files changed this session
   handoff: "Summary"          # Filled at end, cleared on reset

   # Extended fields (use when the task warrants it):
   goal: "Detailed objective"
   user_request: "Original user prompt"
   scope: [paths or modules in play]
   out_of_scope: [what NOT to touch]
   context_sources: [docs and files read for orientation]
   constraints: [must/must-not rules for this task]
   blocked: false
   blocker_reason: ""
   validation_commands: [commands run to verify]
   decisions: [key decisions made]
   risks: [unresolved risks for next session]
   next_actions: [what to do next]
   ```
2. **Configuration**: NO `os.getenv()`/`os.environ` for managed settings. Use `SharedConfig`/`SharedSecurityConfig` directly.
3. **Security**: No inline HMAC/encryption. Use `contextunity.core.token_utils`.
4. **Error Handling**: Exceptions MUST inherit `contextunity.core.exceptions.ContextUnityError`.
5. **Proto Sync**: After `.proto` changes → `uv run scripts/build_protos.py`.
6. **MemPalace Hygiene**: After file add/move/rename/delete → `python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py` + `mempalace_add_drawer` for new docs.
7. **MemPalace Diaries**: Always `agent_name="contextunity"` for diary read/write.
8. **Code Search**: Prefer `ast-grep` (`sg`) over regex for structural searches.
9. **Orientation**: Check `docs/repo_map.txt` before deep file reads.
10. **Retrieval**: Query MemPalace first for architecture/design questions.

## Skill Routing Table

Before starting any significant task, choose at most **1 primary skill** and **0-2 supporting skills**:

| Trigger | Skill |
|---------|-------|
| New feature/platform behavior | `acdd-feature-development` |
| Bug/regression/performance | `diagnose` |
| Code implementation loop | `tdd` |
| Python typing/contracts/errors | `type-validation` |
| Security/auth/tokens/Shield | `security-implementation` |
| Permission denied / Shield mismatch | `security-debug-permission` |
| `.proto` changes | `proto-change` |
| Core SDK/config/errors | `core-contract-change` |
| Architecture/refactor/seams | `architecture-review` |
| File add/move/delete | `mempalace-files-changed` |

## Workflow Routing (Slash Commands)

| Command | Workflow |
|---------|----------|
| `/documentation-standard` | [Documentation Standards](.agents/workflows/documentation-standard.md) |
| `/llm-context` | [LLM Context Collection](.agents/workflows/llm-context.md) |
| `/plan-to-issues` | [Promote plan → Linear issues](.agents/workflows/plan-to-issues.md) |
| `/contextunity-rescan-rule` | [Source Authority & Kickoff](.agents/workflows/contextunity-rescan-rule.md) |
| `/verification-before-completion` | [Agent Verification](.agents/workflows/verification-before-completion.md) |
| `/grill-with-docs` | [Grill Plan With Docs](.agents/workflows/grill-with-docs.md) |
| `/improve-codebase-architecture` | [Improve Architecture](.agents/workflows/improve-codebase-architecture.md) |
| `/prototype` | [Prototype & Sandbox](.agents/workflows/prototype.md) |
