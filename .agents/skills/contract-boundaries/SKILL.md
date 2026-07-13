---
name: contract-boundaries
description: "MANDATORY for Python typing, JSON/gRPC payload seams, config/manifest boundaries, SDK client contracts, and strict basedpyright work in packages/core or service code importing contextunity.core.types. Use before and during any change to types.py, parsing.py, ContextUnit payloads, manifest bundles, or dict[str, object] cleanup."
---

# Contract Boundaries Skill

**Read first:** [docs/architecture/type-boundaries.md](../../../docs/architecture/type-boundaries.md)

This skill encodes the canonical L0–L4 boundary model and the lessons from the
`packages/core` strict-typing sweep. Follow it for **all** typing, payload, and
contract-boundary tasks — not only in core.

## Architecture DoD note

Typed contracts without a **runtime reader** are not a finished feature. After adding
manifest/config/Pydantic models, confirm resolve + caller exist
([TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md)).
Do not mark roadmap tasks done for schema-only PRs.

## When to Use (Mandatory Triggers)

Use as **primary skill** when ANY of these apply:

- Editing `packages/core/src/contextunity/core/types.py`, `parsing.py`, `sdk/types.py`
- Adding/changing `TypeGuard`, `TypeAlias`, TypedDict, or Pydantic bundle models
- Touching `ContextUnit`, `_call_unary`, SDK clients, bootstrap payloads
- Replacing `dict[str, object]`, `Any`, `# type: ignore`, or `cast`
- Loading YAML/TOML/JSON config or manifest dicts
- A user asks for basedpyright / strict typing / honest validation / DRY types

**Supporting skills:** `type-validation` (run toolchain), `core-contract-change` (core edits),
`architecture-review` (import boundaries), `tdd` (behavior tests).

## Procedure

### 1. Classify the Boundary Layer

| If data is… | Layer | Type to use |
|-------------|-------|-------------|
| Raw bytes/text about to parse | L0 | `str` / `bytes` → `parsing.py` |
| Just decoded from JSON/YAML/TOML | L1 | `WireValue` |
| Must be JSON-serializable tree | L2 | `JsonValue` / `JsonDict` + `is_json_*` |
| Open gRPC ContextUnit map | L3 | `ContextUnitPayload` |
| Domain rules / invariants | L4 | Pydantic model or TypedDict |

Never skip layers. Never use a lower layer name for a higher contract.

### 2. Apply Canonical Imports

```python
# Core canonical
from contextunity.core.types import ContextUnitPayload, JsonDict, JsonValue, is_json_dict
from contextunity.core.parsing import json_loads, yaml_load

# SDK re-exports (do not redefine)
from contextunity.core.sdk.types import ToolPayload, StructDataValue
```

Services/extensions: **import only** — never fork `JsonValue` or `ContextUnitPayload`.

### 3. Honest Validation Rules

- **`JsonValue`** in `types.py` **must** stay a PEP 695 `type JsonValue = ...` alias
  (`TypeAliasType`), not a plain `TypeAlias` with quoted `"JsonValue"` forward refs —
  otherwise Pydantic models in other modules (`dict[str, StructDataValue]`) raise
  `PydanticUserError: not fully defined` at runtime while pyright stays green.
- **`TYPE_CHECKING` imports** used in function/class annotations: the module **must**
  have `from __future__ import annotations`, or import the symbol at runtime — else
  `NameError` at import (e.g. worker `RedisHuey`).
- **gRPC `invocation_metadata`**: normalize with any **iterable of `(key, value)` pairs**
  (`tuple`, `grpc.aio.Metadata`, `list`) — never `is_object_list()` alone; tests must
  parametrize all three shapes (see `test_security.py` → `_METADATA_KINDS`).
- `is_json_dict` **must** include recursive `is_json_value` — never shallow `isinstance(dict)`.
- Config load → `ConfigMapping` (= `JsonDict`) only after `is_json_dict`.
- Pydantic bundle fields → `dict[str, WireValue]`, **not** `JsonValue` (RecursionError).
- SDK payloads → annotate `ContextUnitPayload` at **call sites**, not only in `_base.py`.
- Nested JSON metadata/tags → `JsonDict`.
- Router stream wire → `StreamPayload` (= `ContextUnitPayload`); guards check `event_type` only.
- JSON pipeline transformers → subclass `JsonConfigurableTransformer` with `JsonDict` params; domain objects in configure → service `BaseTransformer` override only.
- SDK clients → use `sdk.payload` getters; no `.payload.get(` at call sites.
- Shield-backed prompt contract crosses manifest/SDK/Router/Shield boundaries: manifest carries `prompt_ref` + `prompt_version`, SDK publishes canonical prompt text to Shield, Router fetches by attenuated node token, and Shield enforces project/node/tenant. Do not replace this with ad-hoc prompt text in registration bundles or new per-prompt scopes.
- **Protocol vs `Callable`:** domain factories (graph registry, platform tools, node executors) → `Protocol` with named methods (`RunnableGraphFactory.build()`, `NodeFunc`); bare `Callable` only for decorator hooks, stdlib callbacks, or zero-arg thunks with no product contract. Never `Callable[[], object]` for graphs — see [type-boundaries.md § Protocol vs Callable](../../../docs/architecture/type-boundaries.md).

### 3.1 Narrowing helper routing (§4.5)

Pick **one** path per read site — do not mix semantics:

| Data | Module | When |
|------|--------|------|
| Hard L2 boundary (bad input = error) | `contextunity.core.types` — `is_json_dict`, `is_json_value` | config/manifest load, sanitize before store |
| Key in `ContextUnit.payload` (L3) | `contextunity.core.sdk.payload` — `get_str`, `get_json_dict`, … | SDK clients, gRPC handler field access |
| Bare `object` (best-effort, safe default) | `contextunity.core.narrowing` — `as_str`, `as_json_dict`, `object_attr`, … | graph state, ORM/SQLite cells, third-party getattr, ingestion |

```python
# L3 keyed wire
from contextunity.core.sdk.payload import get_str, get_json_dict_list

# Bare object at service boundary
from contextunity.core.narrowing import as_str, as_json_dict, object_attr
```

Rules:

- Import **`contextunity.core.narrowing` directly** — no service-local `narrow.py` re-exports.
- Do **not** use `as_*` where the contract must **fail** on bad shape; use `is_json_*` + raise.
- Do **not** use `get_*` on non-payload loose dicts when there is no L3 wire contract.
- Domain-only one-offs (single consumer, e.g. DuckDB row shape) → private helper in that module, built on `as_json_dict_list`.
- Prefer core `as_*` over repeated inline `isinstance` / `cast` blocks.

Tests: `packages/core/tests/test_narrowing.py`.

### 4. Forbidden (Do Not Retry)

See §8 in [type-boundaries.md](../../../docs/architecture/type-boundaries.md) (including **Coerce vs validate vs typed store** and service-boundary rules: no `cast`/`Any`/`# type: ignore`; `Mapping`/`Callable` only when required; router `RegisteredProjectConfig` pattern):

- No vendored typeshed stubs, no `Any`, no `cast`, no rule downgrades
- No `TypeAdapter(JsonValue)` at L1
- No duplicate type trees (`StructData` redefined locally)
- No direct `json.loads`/`dumps` outside `parsing.py` in core

### 5. Implement & Propagate

When changing a boundary type:

1. Update canonical definition (`types.py` or `sdk/types.py`)
2. Update all call sites in the same PR (clients, bootstrap, discovery, factory)
3. Update tests expecting old error messages or shapes
4. Update `services/*/tests` if they construct bundles as raw dicts

### 6. Verify (Required Before Handoff)

```bash
uv run basedpyright packages/core/src --warnings
uv run ruff check packages/core/src packages/core/tests
uv run pytest packages/core/tests -q --tb=short
uv run pytest tests/test_architecture_conformance.py -q
```

**Runtime regression guards** (mandatory after typing/security/interceptor/engine changes;
see [type-boundaries.md §8.1](../../../docs/architecture/type-boundaries.md)):

```bash
uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q
uv run --package contextunity-worker pytest services/worker/tests/test_engine_imports.py -q
```

If scope includes other packages/services, extend pyright/pytest to affected paths.
When touching router Pydantic models with `StructDataValue` fields, also run:

```bash
uv run --package contextunity-router pytest packages/core/tests/test_contract_boundaries.py::test_router_model_request_accepts_recursive_metadata -q
```

### 7. Post-Change Sync

- Public API/docstring changes → `griffe-api-docs` skill
- New/moved docs → `mempalace-files-changed` skill
- End session → `handoff` skill

## Session Tracking

In `.agents/agent-run.md`:

```yaml
skills: [contract-boundaries, type-validation]
constraints:
  - "L2 guards on all JSON boundaries"
  - "ContextUnitPayload at SDK call sites"
  - "narrowing: is_json_* vs sdk.payload.get_* vs core.narrowing as_* (§4.5)"
  - "no Any/cast/type: ignore"
validation_commands:
  - "uv run basedpyright packages/core/src --warnings"
  - "uv run ruff check packages/core/src packages/core/tests"
  - "uv run pytest packages/core/tests"
  - "uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q"
  - "uv run --package contextunity-worker pytest services/worker/tests/test_engine_imports.py -q"
```

## Decision Log Template

When you discover a new pitfall, append to the **Lessons Log** table in
`docs/architecture/type-boundaries.md` §8 (one row: approach → why failed).
