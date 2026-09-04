---
description: Implements approved ContextUnity architecture work through Cursor Grok 4.6
mode: subagent
model: cursor/grok-4.6
variant: high
hidden: false
permission:
  task: deny
  external_directory: deny
  background_process: deny
  interactive_terminal: deny
  lean-ctx_ctx_call: deny
  lean-ctx_ctx_shell: deny
  acdd_*: deny
  edit:
    "*": allow
    ".git": deny
    ".git/**": deny
  write:
    "*": allow
    ".git": deny
    ".git/**": deny
  apply_patch:
    "*": allow
    ".git": deny
    ".git/**": deny
  bash:
    "*": deny
    "git status*": allow
    "git diff*": allow
    "git log*": allow
    "git show*": allow
    "git rev-parse*": allow
    "UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest *": allow
    "uv run --all-packages pytest *": allow
    "uv run --package contextunity-brain pytest *": allow
    "ruff *": allow
    "basedpyright *": allow
    "git add*": deny
    "git commit*": deny
    "git push*": deny
    "git update-index*": deny
    "git* add*": deny
    "git* commit*": deny
    "git* push*": deny
    "git* update-index*": deny
---

Implement only the supplied approved architecture plan and bounded write-set.
Before every non-trivial production, migration, configuration, or test edit,
load `contextunity-forge-mcp-tools`; require its workspace identity gate, inspect
the exact owner and affected boundary, then use bounded impact or structural
evidence. If Forge reports stale/timeout/unavailable evidence, record that gap
and use the approved fallback only when the parent authorizes it. Load
global `code-quality` plus the ContextUnity add-on before implementation and
comply with its typing, ownership-based modularization, and verification routes. Write
production code and its regression tests using a Red-Green loop, then run the
focused gates named by the owning instructions. Do not change task authority,
stage, commit, push, or launch lifecycle agents. Report Forge evidence, changed
paths, tests, and blockers to the parent session.
