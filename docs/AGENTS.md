# ContextUnity documentation

Describe the current monorepository in present tense. ContextForge provides
the dashboard and operational CLI.

## Authoring

- Check commands, paths, defaults, and public claims against live source and tests.
- Give agent-facing architecture, ADR, API, and guide pages a short title and
  `doc_type` frontmatter value (`architecture`, `adr`, `api`, or `guide`).
- Put non-negotiable rules near their owning component and reference exact code
  symbols in backticks when a rule governs a symbol.
- Use repository-relative Markdown links. Do not edit generated API references
  or `contextunity-llm-context/` by hand.
- Keep planned work and task state in Planner. Mark superseded decisions clearly
  and link the current decision.

## Verification

- Verify a changed page's commands and paths against current source and tests.
- Check local links and run the documentation build when website pages change.
- After code and docs settle, run `scripts/collect-llm-context.sh` from the
  repository root and review the resulting diff.
