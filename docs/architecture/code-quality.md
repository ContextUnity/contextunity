# ContextUnity Code Quality, Static Typing, and Validation Invariants

This document establishes the canonical standards for Python static typing, linting, and Pydantic model configuration within the ContextUnity monorepo.

---

## 1. Static Typing Guidelines

To maintain runtime predictability and clean compile-time validation:
- **Zero `Any`**: The `Any` type is strictly forbidden across service, package, and module boundaries. Always replace `Any` with specific types, union types, `TypedDict`, generics (`TypeVar`), or `Protocol`.
- **Strong SDK Returns**: All client SDK methods (e.g., `BrainClient`, `RouterClient`) must return strongly-typed models or `TypedDict` objects. Never return generic dictionaries or `dict[str, Any]`.
- **Type Narrowing**: Rely on pattern matching, `isinstance` checks, L2 `TypeGuard`s (`is_json_dict`), or **`contextunity.core.narrowing`** for bare `object` at service boundaries. For L3 `ContextUnit.payload` keys use `contextunity.core.sdk.payload.get_*`. See [type-boundaries.md §4.5](type-boundaries.md).

---

## 2. Scale & Modularization

To keep the codebase maintainable and prevent monolithic file growth:
- **400-Line Limit**: No code file may exceed **400 lines**. If it grows past this limit, split it immediately into logical modules or sub-packages.
- **No Generic Helpers**: Avoid creating generic `helpers.py` or `utils.py` files. Group utility functions by specific domain (e.g., `cortex/steps/`, `modules/providers/`).

---

## 3. Pydantic Model Hardening

All Pydantic models defined or modified within ContextUnity must conform to these constraints:

| Constraint | Pattern / Option | Purpose |
|------------|------------------|---------|
| **Immutability** | `frozen=True` | Enforce read-only configurations, settings, and payload models to prevent side effects. |
| **Strict Parsing** | `model_config = {"extra": "forbid"}` | Forbid unknown fields to catch typos and malformed payloads at the boundaries. |
| **Enum Safety** | `Literal["value1", "value2"]` | Prefer literal types over raw string declarations for discrete state sets. |
| **Bounded Numerics** | `Field(ge=x, le=y)` | Always constrain numerical inputs (timeouts, counts, sizes) to prevent resource exhaustion. |
| **Directory Traversal** | `Field(pattern=r"^[a-zA-Z0-9_-]+$")` | Use regex pattern validation for user-supplied identifiers or filenames. |

---

## 4. Tooling & Conformance Checks

- **Linter**: Python code must format and lint cleanly under `ruff` with standard configurations.
- **Type boundaries**: Follow [type-boundaries.md](type-boundaries.md) and the **`contract-boundaries`** skill (design) → **`type-validation`** skill (toolchain). Tier checklists: [services/router/AGENTS.md](../../services/router/AGENTS.md), [packages/core/AGENTS.md](../../packages/core/AGENTS.md), and each `services/*/AGENTS.md` / `extensions/*/AGENTS.md`. Public summary: [website Code Quality & Types](https://cu.core.dev/development/code-quality/) (`website/src/content/docs/development/code-quality.md`).
- **Imports Boundary Test**: Global package import boundaries are automatically validated by conformance checks. Run `pytest tests/test_architecture_conformance.py` to ensure no service imports extensions or crosses boundary seams.
