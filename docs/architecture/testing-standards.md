# ContextUnity Testing Standards

This document establishes the canonical standards for writing, refactoring, and maintaining test suites within the ContextUnity monorepo.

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

## 4. Mutation Testing (pytest-gremlins)

- Mutation testing is the quality gate for all service modules.
- Ensure that for critical modules (like authentication, Shield policy enforcement, and PIM matching), the mutation score remains high (mutations are actively killed by tests).
- Refer to [mutation-testing.md](file:///home/oleksii/ContextUnity/contextunity/docs/runbooks/mutation-testing.md) for execution procedures.
