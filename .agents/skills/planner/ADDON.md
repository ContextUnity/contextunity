# Planner Repository Add-on

- `repository`: `contextunity`
- `planner_root`: `../planner`
- `plans`: `contextunity/plans`
- `roadmap`: `contextunity/roadmap`
- `mempalace_wing`: `planner-contextunity`
- `documentation`: `docs/**/*.md` excluding `docs/generated/**` and `docs/contextunity-llm-context/**`
- `linear`: true

Planner does not activate codebase-memory or pi-review-agents by default.
ContextUnity may use Forge MCP through its own instructions when code evidence is
needed. Sync plans, roadmap, and allowlisted docs into separate rooms in this
wing.

Use the current Git root as the docs checkout and `CONTEXTUNITY_PLANNER_ROOT`
(default `../planner`) as an independent Planner checkout. Submit separate
changed sets and search only wing `planner-contextunity`.
