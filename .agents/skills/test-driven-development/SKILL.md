---
name: test-driven-development
description: Test-Driven Development (TDD) rules for ContextUnity.
---

# Test-Driven Development (TDD) in ContextUnity

When developing or modifying `contextunity.*` packages or robust project integrations, you must adopt a strict Test-Driven Development workflow. Writing tests *after* the fact is forbidden unless explicitly approved by the human partner.

## The TDD Cycle

1. **RED - Write a Failing Test First**
   - Write the exact behavior you want to see.
   - Run the test via `uv run pytest`.
   - **Verify it fails.** A test that passes before implementation proves nothing and is dangerous.

2. **GREEN - Minimal Code to Pass**
   - Write ONLY the code necessary to make the failing test green.
   - If it involves gRPC boundaries (e.g. `ContextRouter` talking to a tool), use the standard `unittest.mock.MagicMock` or `pytest-asyncio` stubs if no infrastructure is available. *Prefer real infrastructure if possible.*
   - If you need to verify gRPC exception handling, ensure `ContextUnityError` and `grpc_error_handler` behave correctly.

3. **REFACTOR - Clean Up**
   - Only refactor while the tests remain green.

## Good vs. Bad Tests in ContextUnity

<Good>
```python
async def test_tool_binding_requires_capability():
    # Write the expected constraint
    with pytest.raises(ContextUnityError, match="Missing runtime execute capability"):
        await executor.invoke_tool("my_sql_tool", payload, token_with_schema_only)
```
*Tests exactly one architectural constraint explicitly.*
</Good>

<Bad>
```python
async def test_router_flow():
    # Giant monolithic test that tests nothing specifically
    result = await router.execute(payload)
    assert result is not None
```
*Vague, brittle, doesn't test edge cases.*
</Bad>

## Red Flags - STOP AND DELETE CODE
If you do any of the following, delete the code and start over:
- Writing implementation code before writing the test.
- "I'll test after implementation." (Tests-after answer "what does this do?", tests-first answer "what should this do?").
- The test passes immediately on the first run (you are testing existing behavior or testing a mock).
- The test fails but you don't know why.

## Integration with Verification
This skill strictly augments `verification_before_completion`. You cannot mark any code change as verified if you did not write a failing test for it first.
