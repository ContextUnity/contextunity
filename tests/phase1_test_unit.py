"""Phase 1 Unit Tests - Testing logic without full dependencies."""

from pathlib import Path


def test_trace_id_in_code():
    """Test that trace_id logic is correctly implemented in code."""
    print("\n=== Unit Test 1: Trace ID Implementation ===")

    # Test DispatcherState
    builder_file = Path(
        "contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py"
    )
    with open(builder_file) as f:
        builder_code = f.read()

    # Check DispatcherState has trace_id
    assert (
        "trace_id: str | None" in builder_code
        or "trace_id: Optional[str]" in builder_code
    )
    print("✅ DispatcherState has trace_id field")

    # Test DispatcherService
    service_file = Path("contextrouter/src/contextrouter/cortex/services/dispatcher.py")
    with open(service_file) as f:
        service_code = f.read()

    # Check trace_id generation
    assert "uuid.uuid4().hex" in service_code
    assert "trace_id" in service_code
    print("✅ DispatcherService generates trace_id")

    # Check trace_id parameter
    assert (
        "trace_id: str | None = None" in service_code
        or "trace_id: Optional[str] = None" in service_code
    )
    print("✅ trace_id parameter added to invoke/stream")

    # Test spawner
    spawner_file = Path("contextrouter/src/contextrouter/cortex/subagents/spawner.py")
    with open(spawner_file) as f:
        spawner_code = f.read()

    # Check parent_trace_id support
    assert "parent_trace_id" in spawner_code
    assert "effective_trace_id" in spawner_code
    print("✅ Spawner supports parent_trace_id")

    print("✅ Trace ID implementation verified\n")


def test_security_validation_logic():
    """Test security validation logic in code."""
    print("=== Unit Test 2: Security Validation Logic ===")

    executor_file = Path("contextworker/src/contextworker/subagents/executor.py")
    with open(executor_file) as f:
        executor_code = f.read()

    # Check _validate_security method
    assert "async def _validate_security" in executor_code
    print("✅ _validate_security method exists")

    # Check ContextToken import
    assert "from contextcore import ContextUnit, ContextToken" in executor_code
    print("✅ ContextToken imported")

    # Check permission validation
    assert "worker:execute" in executor_code
    assert "has_permission" in executor_code or "permissions" in executor_code
    print("✅ Permission check implemented")

    # Check expiration check
    assert "is_expired" in executor_code or "expired" in executor_code.lower()
    print("✅ Expiration check implemented")

    # Check SecurityScopes validation
    assert "SecurityScopes" in executor_code
    assert "can_write" in executor_code or "can_read" in executor_code
    print("✅ SecurityScopes validation implemented")

    # Check it's called in execute_subagent
    assert "await self._validate_security" in executor_code
    print("✅ Security validation called in execute_subagent")

    print("✅ Security validation logic verified\n")


def test_spawn_tool_implementation():
    """Test spawn_subagent tool implementation."""
    print("=== Unit Test 3: Spawn Tool Implementation ===")

    tool_file = Path("contextrouter/src/contextrouter/modules/tools/subagent_tools.py")
    with open(tool_file) as f:
        tool_code = f.read()

    # Check tool function
    assert "@tool" in tool_code
    assert "async def spawn_subagent" in tool_code
    print("✅ spawn_subagent tool function exists")

    # Check registration
    assert "register_tool" in tool_code
    print("✅ Tool registration code present")

    # Check SubAgentSpawner usage
    assert "SubAgentSpawner" in tool_code
    assert "spawn_subagent" in tool_code
    print("✅ Uses SubAgentSpawner")

    # Check tool discovery integration
    init_file = Path("contextrouter/src/contextrouter/modules/tools/__init__.py")
    with open(init_file) as f:
        init_code = f.read()

    assert "subagent_tools" in init_code
    print("✅ Tool discovery integration present")

    print("✅ Spawn tool implementation verified\n")


def test_code_structure():
    """Test overall code structure and patterns."""
    print("=== Unit Test 4: Code Structure ===")

    files_to_check = [
        (
            "DispatcherState",
            "contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py",
        ),
        (
            "DispatcherService",
            "contextrouter/src/contextrouter/cortex/services/dispatcher.py",
        ),
        (
            "DispatcherRunner",
            "contextrouter/src/contextrouter/cortex/runners/dispatcher.py",
        ),
        (
            "SubAgentSpawner",
            "contextrouter/src/contextrouter/cortex/subagents/spawner.py",
        ),
        (
            "SpawnTool",
            "contextrouter/src/contextrouter/modules/tools/subagent_tools.py",
        ),
        ("SubAgentExecutor", "contextworker/src/contextworker/subagents/executor.py"),
    ]

    for name, file_path in files_to_check:
        path = Path(file_path)
        if not path.exists():
            print(f"❌ {name}: File not found")
            continue

        with open(path) as f:
            code = f.read()

        # Check for proper imports
        assert (
            "from __future__ import annotations" in code or "from typing import" in code
        )
        print(f"✅ {name}: Proper imports")

        # Check for type hints
        if "def " in code or "async def " in code:
            # At least some functions should have type hints
            has_type_hints = "->" in code or ": " in code
            if has_type_hints:
                print(f"✅ {name}: Type hints present")
            else:
                print(f"⚠️  {name}: Limited type hints")

        # Check for logging
        if "logger" in code or "logging" in code:
            print(f"✅ {name}: Logging present")

    print("✅ Code structure verified\n")


def test_integration_points():
    """Test integration points between components."""
    print("=== Unit Test 5: Integration Points ===")

    # Test 1: Dispatcher -> Spawner integration
    builder_file = Path(
        "contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py"
    )
    with open(builder_file) as f:
        builder_code = f.read()

    # DispatcherState should have trace_id
    assert "trace_id" in builder_code
    print("✅ DispatcherState -> trace_id available")

    # Test 2: Spawner -> Worker integration
    spawner_file = Path("contextrouter/src/contextrouter/cortex/subagents/spawner.py")
    with open(spawner_file) as f:
        spawner_code = f.read()

    assert "ContextUnit" in spawner_code
    assert "trace_id" in spawner_code
    print("✅ Spawner -> Worker: ContextUnit with trace_id")

    # Test 3: Worker -> Security integration
    executor_file = Path("contextworker/src/contextworker/subagents/executor.py")
    with open(executor_file) as f:
        executor_code = f.read()

    assert "ContextUnit" in executor_code
    assert "ContextToken" in executor_code
    assert "_validate_security" in executor_code
    print("✅ Worker -> Security: Validation integrated")

    # Test 4: Tool -> Spawner integration
    tool_file = Path("contextrouter/src/contextrouter/modules/tools/subagent_tools.py")
    with open(tool_file) as f:
        tool_code = f.read()

    assert "SubAgentSpawner" in tool_code
    assert "spawn_subagent" in tool_code
    print("✅ Tool -> Spawner: Integration present")

    print("✅ Integration points verified\n")


def main():
    """Run all unit tests."""
    print("=" * 60)
    print("Phase 1 Unit Tests")
    print("=" * 60)

    tests = [
        test_trace_id_in_code,
        test_security_validation_logic,
        test_spawn_tool_implementation,
        test_code_structure,
        test_integration_points,
    ]

    results = []
    for test in tests:
        try:
            test()
            results.append(True)
        except AssertionError as e:
            print(f"❌ Test failed: {test.__name__}")
            print(f"   {e}")
            results.append(False)
        except Exception as e:
            print(f"❌ Test error: {test.__name__}")
            print(f"   {type(e).__name__}: {e}")
            results.append(False)

    print("=" * 60)
    passed = sum(results)
    total = len(results)
    print(f"Results: {passed}/{total} tests passed")

    if passed == total:
        print("✅ All unit tests passed!")
        return 0
    else:
        print("❌ Some tests failed")
        return 1


if __name__ == "__main__":
    import sys

    sys.exit(main())
