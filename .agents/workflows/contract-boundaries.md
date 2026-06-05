# Workflow: Contract Boundaries (`/contract-boundaries`)

Use this workflow when implementing or reviewing **type layers, JSON/gRPC payload
contracts, manifest bundles, or strict basedpyright** work.

## Prerequisites

1. Read [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
2. Activate skill: `.agents/skills/contract-boundaries/SKILL.md`
3. Initialize `.agents/agent-run.md` with `skills: [contract-boundaries]`

## Steps

### 1. Scope & Layer Map

List each file touched and assign L0–L4 layer per data flow.
Flag any `dict[str, object]`, `Any`, `# type: ignore`, or shallow guards.

### 2. Design Check (Grill)

Answer before coding:

- Which canonical type replaces each loose dict?
- Where does L2 validation run?
- **Narrowing route:** hard reject → `is_json_*`; L3 payload key → `sdk.payload.get_*`; bare `object` → `contextunity.core.narrowing` (§4.5)?
- Do Pydantic fields need `WireValue` instead of `JsonValue`?
- Will services import from core or accidentally redefine types?
- If adding/changing recursive aliases (`JsonValue`) or `TYPE_CHECKING` annotations:
  will runtime break? (PEP 695 `type` alias; `from __future__ import annotations`)
- If touching gRPC auth metadata parsing: will `tuple` / `grpc.aio.Metadata` still work?

### 3. Implement

Follow `.agents/skills/contract-boundaries/SKILL.md` procedure §2–5.

### 4. Verify

```bash
uv run basedpyright packages/core/src --warnings
uv run ruff check packages/core/src packages/core/tests
uv run pytest packages/core/tests -q --tb=short
uv run pytest tests/test_architecture_conformance.py -q
```

**Runtime guards** (§8.1 in [type-boundaries.md](../../docs/architecture/type-boundaries.md)) —
required when changing `types.py`, interceptors, Pydantic+`StructDataValue`, or engine annotations:

```bash
uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q
uv run --package contextunity-worker pytest services/worker/tests/test_engine_imports.py -q
```

All green before completion. Fix root cause — no suppressions.
Do not pass interceptor tests with metadata **only** as `list` — use `tuple` and `grpc.aio.Metadata`.

### 5. Document & Handoff

- Update `docs/architecture/type-boundaries.md` §8 if a new pitfall was found
- Run `griffe-api-docs` if public signatures changed
- Run `handoff` skill

## Integration

| Also invoke when… | Skill/workflow |
|-------------------|----------------|
| Core package edits | `core-contract-change` |
| Import/package moves | `architecture-review` |
| Before claiming done | `/verification-before-completion` |
