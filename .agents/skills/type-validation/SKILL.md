---
name: type-validation
description: Enforces strict type-safety and contract integrity in ContextUnity code. Use when adding or refactoring Python code, fixing ty errors, replacing Any, hardening data models, or standardizing exception handling to core platform exceptions.
disable-model-invocation: true
---

# Type Validation

Apply this skill whenever code is changed in `packages/`, `services/`, `extensions/`, or shared project boundaries.

## Core Rules

1. Use platform contracts first.
2. Strengthen types at boundaries before touching internals.
3. Remove `Any` unless strictly unavoidable.
4. Validate dynamic inputs explicitly.
5. Use semantic `contextunity.core.exceptions` subclasses, never generic built-ins for platform failures.
6. Avoid abstraction leaks and cyclic imports; use contract modules (`Protocol`/`TypedDict`/interfaces) at boundaries.
7. Treat schema/helper extraction as default optimization: if 2+ files share shape/cast/bridge logic, extract a reusable contract/helper module.

## Mandatory Workflow

1. Run type-checker and capture errors.
2. Group fixes by boundary/domain (not random single-line edits).
3. For each fix:
   - select the narrowest correct type;
   - add runtime narrowing (`isinstance`, guards) for dynamic input;
   - replace generic exceptions with platform exceptions;
   - prefer existing contracts/models; create new ones only when needed.
   - check if repeated schema/cast/normalization logic should be extracted to `contracts.py`, `types.py`, or `bridges.py`.
4. Re-run lint + type-check.
5. Confirm no new suppressions were introduced (`type: ignore`, `pyright ignore`) unless unavoidable and justified inline.

## Typing Standards

- Prefer:
  - `TypedDict` for JSON-like payload shapes;
  - `Protocol` for behavior contracts;
  - `Mapping[...]` over `dict[...]` in read-only/covariant APIs;
  - `TypeAlias` for repeated semantic structures.
- Avoid:
  - untyped `dict`, `list`, `tuple`;
  - broad `object` payloads without narrowing;
  - implicit shape assumptions from external input.
- `Any` policy:
  - default: forbidden;
  - exception: isolated integration seams only;
  - every `Any` must have a short comment explaining why stronger typing is not feasible.

## Data and Contract Hygiene

- Reuse existing platform models/contracts where possible.
- Do not let `ContextUnit` shape drift or leak into ad-hoc dictionaries.
- Keep serialization/parsing contracts symmetric and explicit.
- If dict variance is an issue, switch API params from `dict` to `Mapping` where mutation is not required.
- At service boundaries, prefer explicit schemas (`TypedDict`/Pydantic/Protocol) over loose payload dicts.
- Treat contract reuse as default: before adding a new model, check existing `core` contracts and aliases first.

## Exception Standards

- Do not raise bare `Exception`, `ValueError`, `TypeError`, `RuntimeError`, `PermissionError` for platform/domain failures.
- Use semantically correct core exceptions (for example: configuration, security, platform service, redis connection, etc.).
- If catching broad exceptions from third-party libs, re-wrap into a proper `ContextUnityError` subclass with clear context.
- In gRPC handlers, always map failures through platform error handlers/registry and keep error semantics stable.

## Import and Abstraction Integrity

- If an import cycle appears:
  - do not suppress first;
  - extract shared interface/types to a boundary contract module;
  - update consumers to depend on the boundary module.
- Use local lazy imports only when needed for optional/heavy deps, not to hide architecture problems.
- If a module starts accumulating multiple cycle suppressions, extract a dedicated `contracts` boundary module.
- Repeated state-bridge casts must be centralized in helper bridges instead of copy-pasted inline casts.
- Prefer relative imports for intra-package references up to 3 levels (`.`, `..`, `...`). Use absolute imports only when crossing package boundaries or when relative form would exceed 3 dots.

## Required Architecture Checks

- Validate that `ContextUnit` envelope remains the single inter-service payload contract.
- Confirm no cross-layer leakage from `projects/*` into `contextunity.*` platform packages.
- When touching security/auth paths, ensure token/provider contracts remain project-scoped and fail-closed.

## Optimization Heuristics (While Fixing Types)

- Collapse duplicate shape aliases into shared `types.py` modules.
- Prefer one reusable narrowing helper over repeated inline `cast(...)` blocks.
- Replace repeated runtime key checks with schema validation when the same payload shape appears in 3+ places.
- Promote recurring cross-file conversion logic to dedicated helper bridges (e.g., `PlatformState -> AgentState/SqlState`), then reuse everywhere.

## Verification Commands

Run from repo root:

```bash
uv run ruff check <paths>
uv run ruff format --check <paths>
uvx ty check <paths>
```

For broader sweeps:

```bash
uvx ty check packages/core/src
```

## Done Criteria

- Lint clean.
- Type-check clean for touched scope.
- No new unjustified ignores.
- Contracts strengthened (not weakened).
- Exception semantics aligned with platform model.
