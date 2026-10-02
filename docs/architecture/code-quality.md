---
title: "ContextUnity Code Quality, Static Typing, and Validation Invariants"
doc_type: architecture
---

# ContextUnity Code Quality, Static Typing, and Validation Invariants

This document establishes the canonical standards for Python static typing, linting, and Pydantic model configuration within the ContextUnity monorepo.

> [!IMPORTANT]
> Invariant: A feature is complete only when its public contract, resolved configuration, production caller, runtime gate, security boundary, failure-path tests, and current documentation are present where applicable.

---

## 0. Delivery completeness and architecture discipline

**Anti-goal:** closing a milestone / issue checkbox without a production architecture slice.

Use [delivery readiness](delivery-readiness.md) for the repository completion
checks.

### Clean architecture over “done”

A change is **not** complete when only unit tests for a pure helper pass. Complete means:

1. **Contract** (types/schema/proto) where the feature is public
2. **Resolve** (config merge, fail-closed invalid input)
3. **Runtime caller** (node, workflow, RPC, CLI — whatever the product uses)
4. **Gate** (default-off rollout when appropriate; documented env/yml)
5. **Security** for path/file/token/event seams the feature introduces
6. **Tests** for success, gate-off, reject, and missing-evidence paths
7. **Docs/registry** updated in the same task when public config/API changes

### Forbidden “done” shapes

- Schema or Pydantic model with no runtime reader
- Pure library with no production caller
- Compat wrappers that avoid fixing the real call site
- Dead config keys (C0/C1) that nothing resolves
- Implicit pins that disable the policy under test
- Test-only glue exported as production API
- Claiming done while task-file blockers remain

### Agent enforcement

- Prefer leaving a task **open** over a false green milestone.
- The direct `builder`, `type-validation`, `security-implementation`, and
  `handoff` skills must treat the checklist above as part of their exit criteria.
- Apply the checklist before recording task completion.

---

## 1. Static Typing Guidelines

To maintain runtime predictability and clean compile-time validation:
- **Zero `Any`**: The `Any` type is strictly forbidden across service, package, and module boundaries. Always replace `Any` with specific types, union types, `TypedDict`, generics (`TypeVar`), or `Protocol`.
- **Strong SDK Returns**: All client SDK methods (e.g., `BrainClient`, `RouterClient`) must return strongly-typed models or `TypedDict` objects. Never return generic dictionaries or `dict[str, Any]`.
- **Type Narrowing**: Rely on pattern matching, `isinstance` checks, L2 `TypeGuard`s (`is_json_dict`), or **`contextunity.core.narrowing`** for bare `object` at service boundaries. For L3 `ContextUnit.payload` keys use `contextunity.core.sdk.payload.get_*`. See [type-boundaries.md §4.5](type-boundaries.md).

---

## 2. Scale & Modularization (Anti-God-Module, Not Micro-Fragmentation)

Modularity must serve readability, domain cohesion, and testability:

- **When to keep files together:**
  1. *High Domain Cohesion*: Closely coupled models, schemas, and direct transform operations belonging to one functional capability.
  2. *Single Pipeline Flow*: Sequential state transitions, request processing, or parsing pipelines where top-to-bottom reading provides full clarity.
  3. *Internal State Sharing*: Code that would otherwise require exposing internal implementation details or creating synthetic DTOs just to communicate across file boundaries. Cohesive files up to 600–1000 lines are preferred over fragmented multi-file chains.

- **When to split into separate modules:**
  1. *Layer Boundaries*: Clear separation between external protocol/gRPC ingress, core domain business logic, and database persistence/storage adapters.
  2. *Independent Reusability*: A component has distinct callers across the codebase and can be unit-tested hermetically without mocking its parent.
  3. *Independent Change Velocity*: Subsystems that evolve on different cadences (e.g., pluggable provider integrations vs core pipeline engine).

- **Structure Guidelines:**
  - File organization reflects system architecture, not line counters.
  - Group functions into domain-focused modules with clear ownership.

---

## 3. Pydantic Model Hardening

All Pydantic models defined or modified within ContextUnity must conform to these constraints:

| Constraint | Pattern / Option | Purpose |
|------------|------------------|---------|
| **Immutability** | `frozen=True` | Enforce read-only configurations, settings, and payload models to prevent side effects. |
| **Strict Parsing** | `model_config = {"extra": "forbid"}` | Forbid unknown fields to catch typos and malformed payloads at the boundaries. |
| **Enum Safety** | `Literal["value1", "value2"]` | Prefer literal types over raw string declarations for discrete state sets. |
| **Bounded Numerics** | `Field` with `ge` and `le` constraints | Always constrain numerical inputs (timeouts, counts, sizes) to prevent resource exhaustion. |
| **Directory Traversal** | `Field` with a restrictive `pattern` | Use regex pattern validation for user-supplied identifiers or filenames. |

---

## 4. Tooling & Conformance Checks

- **Linter**: Python code must format and lint cleanly under `ruff` with standard configurations.
- **Type boundaries**: Follow [type-boundaries.md](type-boundaries.md) and the ContextUnity ACDD contract-boundaries reference (design) → **`type-validation`** skill (toolchain). Tier checklists: [services/router/AGENTS.md](../../services/router/AGENTS.md), [packages/core/AGENTS.md](../../packages/core/AGENTS.md), and each `services/*/AGENTS.md` / `extensions/*/AGENTS.md`. Public summary: [website Code Quality & Types](https://cu.core.dev/development/code-quality/) (`website/src/content/docs/development/code-quality.md`).
- **Imports Boundary Test**: Global package import boundaries are automatically validated by conformance checks. Run `pytest tests/test_architecture_conformance.py tests/contracts/test_architecture_*.py` to ensure no service imports extensions or crosses boundary seams.
