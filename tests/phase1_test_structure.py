"""Test Phase 1: Structure and Syntax Validation."""

import ast
import sys
from pathlib import Path


def test_file_syntax(file_path: str):
    """Test that a Python file has valid syntax."""
    path = Path(file_path)
    if not path.exists():
        print(f"❌ File not found: {file_path}")
        return False
    
    try:
        with open(path, 'r', encoding='utf-8') as f:
            source = f.read()
        ast.parse(source)
        print(f"✅ Syntax valid: {file_path}")
        return True
    except SyntaxError as e:
        print(f"❌ Syntax error in {file_path}: {e}")
        return False
    except Exception as e:
        print(f"❌ Error reading {file_path}: {e}")
        return False


def test_trace_id_in_state():
    """Test that trace_id is in DispatcherState."""
    file_path = "contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py"
    path = Path(file_path)
    
    if not path.exists():
        print(f"❌ File not found: {file_path}")
        return False
    
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check for trace_id in DispatcherState
    if "trace_id" in content and "DispatcherState" in content:
        # Check that it's in the TypedDict
        if "trace_id: str | None" in content or "trace_id: Optional[str]" in content:
            print("✅ trace_id found in DispatcherState")
            return True
    
    print("❌ trace_id not found in DispatcherState")
    return False


def test_security_validation():
    """Test that security validation method exists."""
    file_path = "contextworker/src/contextworker/subagents/executor.py"
    path = Path(file_path)
    
    if not path.exists():
        print(f"❌ File not found: {file_path}")
        return False
    
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check for _validate_security method
    if "_validate_security" in content:
        if "ContextToken" in content and "SecurityScopes" in content:
            print("✅ Security validation method found")
            return True
    
    print("❌ Security validation method not found")
    return False


def test_spawn_tool():
    """Test that spawn_subagent tool exists."""
    file_path = "contextrouter/src/contextrouter/modules/tools/subagent_tools.py"
    path = Path(file_path)
    
    if not path.exists():
        print(f"❌ File not found: {file_path}")
        return False
    
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check for spawn_subagent function
    if "spawn_subagent" in content and "@tool" in content:
        if "register_tool" in content:
            print("✅ spawn_subagent tool found and registered")
            return True
    
    print("❌ spawn_subagent tool not found")
    return False


def main():
    """Run all structure tests."""
    print("=== Testing Phase 1: Structure and Syntax ===\n")
    
    files_to_test = [
        "contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py",
        "contextrouter/src/contextrouter/cortex/services/dispatcher.py",
        "contextrouter/src/contextrouter/cortex/runners/dispatcher.py",
        "contextrouter/src/contextrouter/cortex/subagents/spawner.py",
        "contextrouter/src/contextrouter/modules/tools/subagent_tools.py",
        "contextworker/src/contextworker/subagents/executor.py",
    ]
    
    results = []
    
    # Test syntax
    print("1. Testing syntax...")
    for file_path in files_to_test:
        results.append(test_file_syntax(file_path))
    
    print("\n2. Testing trace_id in DispatcherState...")
    results.append(test_trace_id_in_state())
    
    print("\n3. Testing security validation...")
    results.append(test_security_validation())
    
    print("\n4. Testing spawn_subagent tool...")
    results.append(test_spawn_tool())
    
    print("\n" + "="*50)
    passed = sum(results)
    total = len(results)
    print(f"Results: {passed}/{total} tests passed")
    
    if passed == total:
        print("✅ All structure tests passed!")
        return 0
    else:
        print("❌ Some tests failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
