# ContextUnity Testing Standards

This document establishes the canonical standards for writing, refactoring, and maintaining test suites within the ContextUnity monorepo.

**Local / production placement:** contracts must stay identical across backends. See [local-prod-parity.md](local-prod-parity.md) for the matrix (storage, Worker PATH L vs PATH T, Shield posture, object stores). Worker PATH L tests must not require a Temporal process; Huey simulate-success is not valid evidence.

**How to run tests:** TDD loop and verification widening — `../plugins/acdd-workflow/skills/tdd/SKILL.md`. Full gate / lane map (**PATH L CLI local** vs **prod-like Compose Postgres** vs unit/inproc vs Compose E2E) — `.agents/skills/contextunity-acdd/references/testing.md` (entry: `./scripts/hooks/pre-push`). Do not document manual `export BRAIN_TEST_DSN=…` as the primary path.

---

## 1. Assertion Standards

To prevent fragile test suites and reduce test maintenance overhead:
- **Assert Behavior**: Test what the system *does*, not what it *says*. Assert on side effects, returned structures, schema compliance, or specific exception classes raised.
- **Avoid Message Assertions**: Never assert on the exact string content of error messages or logs, unless verifying distinct error paths that raise the identical exception type. In such cases, use short keywords in the `match=` parameter.
- **Failures Fail Openly**: Avoid wrapping assertion assertions in try/except blocks; let exceptions bubble up naturally to provide clean tracebacks.

---

## 2. High-Fidelity Fakes over MagicMock

- **Minimize MagicMock**: Avoid generic `unittest.mock.MagicMock` or `pytest-mock` patches for complex components. MagicMock silently swallows typing mistakes and passes incorrect method invocations.
- **In-Memory Fakes**: Prefer fast, type-safe, in-memory fakes (e.g., `FakeRedisDict`, in-memory SQLite databases, or in-process local gRPC test servers).
- **Correctness**: Fakes must behave identically to real services under both success and failure states, verifying serialization and validation boundaries.

---

## 3. Test Deletion Policies

Regularly prune the test suite to keep execution times fast and code paths readable:
- **Always Delete**:
  - Pydantic echo tests (e.g., asserting that `frozen=True` or `extra="forbid"` raise validation errors, which is testing Pydantic itself).
  - Constructor default value audits (asserting default field values).
  - Import/export verification.
  - Standard library behavior echo tests.
- **Delete when Duplicate**:
  - Overlapping unit and integration tests checking the same behavior. Keep the one with the higher fidelity / behavior coverage.
- **Delete with Care**:
  - Asserting against static YAML structures or hardcoded prompt templates.

---

## 4. Mutation testing (pytest-gremlins)

- Mutation testing is a targeted confidence tool for high-risk policy,
  authentication, security, and branching logic; it is not an unconditional
  gate for every module.
- Required lanes remain those defined by the ContextUnity ACDD testing procedure and pre-push hook.
- See [mutation-testing.md](../runbooks/mutation-testing.md) for the supported
  changed-code workflow and interpretation rules.
