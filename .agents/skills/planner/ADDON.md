# Planner Repository Add-on

- `repository`: `contextunity`
- `planner_root`: `../planner`
- `plans`: `contextunity/plans`
- `roadmap`: `contextunity/roadmap`
- `mempalace_wing`: `planner-contextunity`
- `documentation`: `docs/**/*.md` excluding `docs/generated/**` and `docs/contextunity-llm-context/**`
- `linear`: true

Planner does not activate code-discovery or review agents by default.
Use live source and tests for code evidence. Sync plans, roadmap, and
allowlisted docs into separate rooms in this wing.

Use the current Git root as the docs checkout and `CONTEXTUNITY_PLANNER_ROOT`
(default `../planner`) as an independent Planner checkout. Submit separate
changed sets and search only wing `planner-contextunity`.
