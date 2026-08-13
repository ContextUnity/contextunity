# Contract boundaries (ContextUnity)

**Leading word:** boundary layer. **Single writer** for each canonical type.

**Read first:** `docs/architecture/type-boundaries.md`.

## Pre-code gate

[evidence-routing.md](evidence-routing.md) before editing types, payloads, SDK,
proto-adjacent, config, or manifest seams. For prior contract decisions, use the
Planner `mempalace` skill and its `references/working-memory.md` procedure.

## DoD

Typed contracts without a **runtime reader** are unfinished. After adding
manifest/config/Pydantic models, confirm resolve + caller
(`planner/roadmap/TASK_DEFINITION_OF_DONE.md`).

## Layers (do not skip)

| Data | Layer | Type |
|---|---|---|
| Raw bytes/text about to parse | L0 | `str`/`bytes` → `parsing.py` |
| Just decoded JSON/YAML/TOML | L1 | `WireValue` |
| JSON-serializable tree | L2 | `JsonValue` / `JsonDict` + `is_json_*` |
| Open gRPC ContextUnit map | L3 | `ContextUnitPayload` |
| Domain invariants | L4 | Pydantic / TypedDict |

## Canonical imports

```python
from contextunity.core.types import ContextUnitPayload, JsonDict, JsonValue, is_json_dict
from contextunity.core.parsing import json_loads, yaml_load
from contextunity.core.sdk.types import ToolPayload, StructDataValue
```

Services/extensions: import only — never fork `JsonValue` / `ContextUnitPayload`.

## Hard rules (summary)

- `JsonValue` stays PEP 695 `type` alias (Pydantic + pyright honesty)
- `TYPE_CHECKING` symbols need `from __future__ import annotations` or runtime import
- gRPC metadata: any iterable of `(key, value)` pairs — not `is_object_list` alone
- `is_json_dict` is recursive; config load only after it
- L3 keys → `contextunity.core.sdk.payload` getters
- Bare `object` → `contextunity.core.narrowing` (`as_*`)
- No `Any` / `cast` / `# type: ignore` / vendored stubs for convenience
- One primitive return value must never change domain meaning across direct,
  spool, cache, fallback, import, or legacy paths. Use distinct `NewType`/value
  objects or an explicit tagged/composite result, and test parity across paths.
- Every persistence path must accept or construct the same canonical validated
  aggregate before any backend write. Live ingress, direct storage writes,
  import/export, replay, migration, and fixtures may not substitute partial
  nested-model validation or bypass the aggregate validator.
- Full forbidden list and lessons: type-boundaries.md §8 / §8.1

### Branches (retired separate ads)

| Former skill | Treat as |
|---|---|
| `core-contract-change` | this reference + core package AGENTS |
| `type-validation` | verify section below |
| `proto-change` | this reference + proto package process |

## Verify

```bash
uv run basedpyright packages/core/src --warnings
uv run ruff check packages/core/src packages/core/tests
uv run pytest packages/core/tests -q --tb=short
uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q
uv run pytest tests/test_architecture_conformance.py -q
```

## Done

Boundary layer chosen; canonical type used; callers updated; verify commands green.
