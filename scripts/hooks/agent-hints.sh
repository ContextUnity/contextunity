#!/usr/bin/env bash
# Agent hints printed when pre-commit quality checks fail.
# Exit-code bitmask (sum): ruff-check=1, ruff-format=2, pyright=4, pytest=8.

_agent_hint_ruff_check() {
  cat <<'EOF'

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🤖 AGENT HINT — ruff check failed (exit bit +1)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
• Hook already ran:      uv run ruff check --fix .
• Fix remaining issues manually in touched files; match import/style in the package.
• Re-run hook:           uv run pre-commit run quality-gate --all-files
• Do not disable rules inline unless the repo already uses that pattern nearby.
EOF
}

_agent_hint_ruff_format() {
  cat <<'EOF'

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🤖 AGENT HINT — ruff format failed (exit bit +2)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
• Hook already ran:      uv run ruff format .
• If files changed:      git add the formatted paths and re-commit.
• Manual re-run:         uv run ruff format .
EOF
}

_agent_hint_pyright() {
  cat <<'EOF'

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🤖 AGENT HINT — basedpyright failed (exit bit +4)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
• Read FIRST:  docs/architecture/type-boundaries.md
• Procedure:   .agents/skills/contextunity-acdd/references/contract-boundaries.md
• Run:         uv run basedpyright --project pyrightconfig.json --warnings  (0 errors, 0 warnings)
• FORBIDDEN without inline justification:
    - Any / explicit Any
    - cast()
    - # type: ignore / # pyright: ignore
• Prefer: contextunity.core.narrowing (as_str, as_json_dict, …),
  sdk.payload.get_* for L3 keys, isinstance narrowing, Protocol.
• Django hosts: types/django/stubs — never broad django/__init__.pyi.
• Fix the type at the boundary; do not suppress to green the hook.
EOF
}

# Printed before basedpyright runs (proactive; agents often only watch live output).
_agent_hint_pyright_before() {
  cat <<'EOF'
🤖 AGENT — basedpyright (strict 0/0)
Forbidden escape hatches: Any, cast(), # type: ignore / # pyright: ignore.
Fix types at the boundary (narrowing / Protocol / typed payloads), do not suppress.
EOF
}

_agent_hint_pytest() {
  cat <<'EOF'

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🤖 AGENT HINT — pytest (staged areas) failed (exit bit +8)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. Reproduce the exact failure first (quiet, then short TB):
   UV_CACHE_DIR=/tmp/contextunity-uv-cache \\
     uv run --all-packages pytest <failed-test-or-dir> --lf -q --tb=short
   Use -vv only if the short traceback is still opaque — once, then revert to -q.2. Classify the broken contract before editing:
   import/runtime, payload/schema, tenant/security, persistence, or behavior.
3. Fix behavior, not assertions. Do not use skip/xfail or broad mocks to pass.
4. Prove the test covers the bug:
   - the test must fail on the buggy implementation
   - add the smallest regression test for the contract
   - include boundary-value cases when the bug is a branch/guard issue
5. Typing/security/exceptions touch: also run
    packages/core/tests/test_contract_boundaries.py
    packages/core/tests/test_security.py
    packages/core/tests/test_exceptions_contract.py
   tests/test_architecture_conformance.py
   Domain raises must be ContextUnityError (+ @register_error), not ValueError/Exception.
6. Critical contract/router/security changes: run mutation tests when practical:
   scripts/gremlins-changed.sh
   If mutants survive, add targeted tests or document equivalent mutants.
7. Need full suite before push:
   ./scripts/hooks/pre-push
EOF
}

print_agent_hints() {
  local code="${1:-0}"
  if (( code == 0 )); then
    return 0
  fi
  echo ""
  echo "╔══════════════════════════════════════════════════════════╗"
  echo "║  Pre-commit failed (combined exit code: ${code})              ║"
  echo "╚══════════════════════════════════════════════════════════╝"
  if (( code & 1 )); then _agent_hint_ruff_check; fi
  if (( code & 2 )); then _agent_hint_ruff_format; fi
  if (( code & 4 )); then _agent_hint_pyright; fi
  if (( code & 8 )); then _agent_hint_pytest; fi
}
