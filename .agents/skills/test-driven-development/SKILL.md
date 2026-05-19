---
name: test-driven-development
description: Test-Driven Development (TDD) rules for ContextUnity.
---

When developing or modifying `contextunity.*` packages or robust project integrations, you must adopt the **ACDD (Agentic Contract-Driven Development)** methodology. TDD is the final step of ACDD.

## The ACDD Prerequisite
Before writing code, you MUST have:
1. **Golden Scenario**: A defined observable success criterion.
2. **Contract**: Documented inputs, outputs, and invariants.
3. **Interface**: The minimal API/CLI surface defined.
4. **Agent Skill**: Instructions for how an agent uses this feature.
5. **Development (TDD)**: Only then do you write the test and code.

## TDD Cycle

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

<Good>
```python
async def test_tool_binding_requires_capability():
    with pytest.raises(ContextUnityError, match="Missing runtime execute capability"):
        await executor.invoke_tool("my_sql_tool", payload, token_with_schema_only)
```
*Tests exactly one architectural constraint explicitly.*
</Good>

<Bad>
```python
async def test_router_flow():
    result = await router.execute(payload)
    assert result is not None
```
*Vague, brittle, doesn't test edge cases.*
</Bad>

If you do any of the following, delete the code and start over:

- Writing implementation code before writing the test.
- "I'll test after implementation." (Tests-after answer "what does this do?", tests-first answer "what should this do?").
- The test passes immediately on the first run (you are testing existing behavior or testing a mock).
- The test fails but you don't know why.

This skill strictly augments `verification_before_completion`. You cannot mark any code change as verified if you did not write a failing test for it first.

## Mutation Testing (pytest-gremlins)

Mutation testing is the **quality gate** for all services. No test hardening task is complete until gremlins results are analyzed.

### Tool: pytest-gremlins

### Running

```bash
# Single service — full run with caching + parallel
pytest --gremlins --gremlin-cache --gremlin-parallel --gremlin-workers=4 \
       --gremlin-batch --gremlin-executor=fork --gremlin-report=console \
       -o "addopts=" -q services/shield/tests/

# Changed services only (pre-commit hook)
scripts/gremlins-changed.sh

# With HTML report
pytest --gremlins --gremlin-cache --gremlin-parallel --gremlin-workers=4 \
       --gremlin-batch --gremlin-executor=fork --gremlin-report=html \
       -o "addopts=" -q services/shield/tests/
```

### Interpreting Results

| Status | Meaning | Action |
|--------|---------|--------|
| **Zapped** (killed) | Test detected the mutation | ✅ Good |
| **Survived** | Mutation didn't break any test | Write test or classify as equivalent |
| **Error** | Mutation caused import/runtime error | Usually equivalent — verify manually |

### Performance

- Cold run: ~2 min per 500 mutants (4 workers)
- Cached (no code changes): ~8 seconds
- Coverage-guided: only runs relevant tests per mutant (1/N vs N/N)

### Configuration

pytest-gremlins is installed workspace-wide via root `pyproject.toml`. No per-service config needed.

Key flags:
- `--gremlin-cache` — skip unchanged code on re-runs
- `--gremlin-parallel` + `--gremlin-workers=N` — parallel execution
- `--gremlin-batch` — batch mode (reduces subprocess overhead)
- `--gremlin-executor=fork` — fork-based execution (fastest on Linux)
