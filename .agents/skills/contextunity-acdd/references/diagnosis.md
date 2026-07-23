# Diagnosis appendix (ContextUnity)

**Leading word:** root cause.

Generic loop: the generic plugin `diagnose` skill. This file is CU-only symptoms and
commands.

## Extra evidence

- `docs/repo_map.txt` for entrypoints when present
- gRPC payloads, `ContextToken` scopes, request metadata
- Typing-refactor symptoms (`docs/architecture/type-boundaries.md` §8.1):
  - `no token` / `caller=anonymous` → metadata container shape (`tuple` vs `list`)
  - `NameError` for deferred symbols → missing `from __future__ import annotations`
  - `PydanticUserError` / `JsonValue` → must be PEP 695 `type` alias in core

## Commands

```bash
uv run ruff check .
uv run --all-packages pytest <reproduction> -q --tb=short
```

Lane honesty: [testing.md](testing.md). Evidence disagreements:
[evidence-routing.md](evidence-routing.md).

## Done

Same as generic diagnose, plus CU symptom checked if applicable.
