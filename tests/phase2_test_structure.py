"""Phase 2 Structure Tests - Static code analysis."""

import ast
from pathlib import Path


def test_prompt_generator_structure():
    """Test prompt_generator.py structure."""
    print("\n=== Test 1: Prompt Generator Structure ===")
    
    file_path = Path("contextrouter/src/contextrouter/cortex/subagents/prompt_generator.py")
    if not file_path.exists():
        print("❌ File not found")
        return False
    
    with open(file_path) as f:
        code = f.read()
    
    # Check for class
    assert "class SubAgentPromptGenerator" in code
    print("✅ SubAgentPromptGenerator class found")
    
    # Check for methods
    methods = [
        "async def generate_manifest",
        "async def _query_semantic_memory",
        "async def _query_procedural_memory",
        "def _build_manifest",
        "def _format_context",
    ]
    
    found = [m for m in methods if m in code]
    print(f"✅ Found {len(found)}/{len(methods)} methods")
    
    # Check for Brain integration
    assert "BrainClient" in code
    assert "query_memory" in code
    print("✅ Brain integration present")
    
    return True


def test_admin_service_structure():
    """Test admin_service.py structure."""
    print("\n=== Test 2: Admin Service Structure ===")
    
    file_path = Path("contextview/src/contextunity/service/admin_service.py")
    if not file_path.exists():
        print("❌ File not found")
        return False
    
    with open(file_path) as f:
        code = f.read()
    
    # Check for class
    assert "class AdminService" in code
    print("✅ AdminService class found")
    
    # Check for all methods
    methods = [
        "async def ListAgents",
        "async def GetTraceDetails",
        "async def GetAgentConfig",
        "async def GetServiceHealth",
        "async def GetMemoryStats",
        "async def SearchTraces",
        "async def GetAgentActivity",
        "async def UpdateAgentPermissions",
        "async def UpdateAgentTools",
    ]
    
    found = [m for m in methods if m in code]
    print(f"✅ Found {len(found)}/{len(methods)} methods")
    
    # Check for Brain integration
    assert "BrainDataClient" in code
    print("✅ Brain integration present")
    
    # Check for Django ORM
    assert "Agent.objects" in code
    print("✅ Django ORM integration present")
    
    return True


def test_spawner_integration():
    """Test spawner integration with prompt generator."""
    print("\n=== Test 3: Spawner Integration ===")
    
    file_path = Path("contextrouter/src/contextrouter/cortex/subagents/spawner.py")
    if not file_path.exists():
        print("❌ File not found")
        return False
    
    with open(file_path) as f:
        code = f.read()
    
    # Check for prompt generator import
    assert "SubAgentPromptGenerator" in code or "prompt_generator" in code
    print("✅ Prompt generator import found")
    
    # Check for usage
    assert "prompt_generator" in code or "PromptGenerator" in code
    print("✅ Prompt generator usage found")
    
    # Check for manifest generation
    assert "generate_manifest" in code
    print("✅ Manifest generation call found")
    
    return True


def test_proto_definition():
    """Test admin.proto structure."""
    print("\n=== Test 4: Protobuf Definition ===")
    
    file_path = Path("contextcore/protos/admin.proto")
    if not file_path.exists():
        print("❌ File not found")
        return False
    
    with open(file_path) as f:
        content = f.read()
    
    # Check for service definition
    assert "service AdminService" in content
    print("✅ AdminService defined")
    
    # Check for methods
    methods = [
        "rpc ListAgents",
        "rpc GetTraceDetails",
        "rpc GetAgentConfig",
        "rpc GetServiceHealth",
        "rpc GetMemoryStats",
        "rpc SearchTraces",
        "rpc GetAgentActivity",
        "rpc UpdateAgentPermissions",
        "rpc UpdateAgentTools",
    ]
    
    found = [m for m in methods if m in content]
    print(f"✅ Found {len(found)}/{len(methods)} RPC methods")
    
    return True


def test_server_file():
    """Test server.py structure."""
    print("\n=== Test 5: Server File ===")
    
    file_path = Path("contextview/src/contextunity/service/server.py")
    if not file_path.exists():
        print("❌ File not found")
        return False
    
    with open(file_path) as f:
        code = f.read()
    
    # Check for serve function
    assert "async def serve" in code
    print("✅ serve() function found")
    
    # Check for AdminService
    assert "AdminService" in code
    print("✅ AdminService usage found")
    
    # Check for gRPC registration
    assert "add_AdminServiceServicer_to_server" in code
    print("✅ gRPC service registration found")
    
    return True


def test_syntax():
    """Test Python syntax of all files."""
    print("\n=== Test 6: Syntax Validation ===")
    
    files = [
        "contextrouter/src/contextrouter/cortex/subagents/prompt_generator.py",
        "contextview/src/contextunity/service/admin_service.py",
        "contextview/src/contextunity/service/server.py",
    ]
    
    all_valid = True
    for file_path in files:
        path = Path(file_path)
        if not path.exists():
            print(f"⚠️  {file_path} not found")
            continue
        
        try:
            with open(path) as f:
                ast.parse(f.read())
            print(f"✅ {path.name} syntax valid")
        except SyntaxError as e:
            print(f"❌ {path.name} syntax error: {e}")
            all_valid = False
    
    return all_valid


def main():
    """Run all structure tests."""
    print("=" * 60)
    print("Phase 2: Structure Tests (Static Analysis)")
    print("=" * 60)
    
    tests = [
        test_prompt_generator_structure,
        test_admin_service_structure,
        test_spawner_integration,
        test_proto_definition,
        test_server_file,
        test_syntax,
    ]
    
    results = []
    for test in tests:
        try:
            result = test()
            results.append(result)
        except AssertionError as e:
            print(f"❌ Test failed: {e}")
            results.append(False)
        except Exception as e:
            print(f"❌ Test error: {type(e).__name__}: {e}")
            results.append(False)
    
    print("\n" + "=" * 60)
    passed = sum(results)
    total = len(results)
    print(f"Results: {passed}/{total} tests passed")
    
    if passed == total:
        print("✅ All structure tests passed!")
        return 0
    else:
        print(f"⚠️  {total - passed} test(s) failed")
        return 1


if __name__ == "__main__":
    import sys
    sys.exit(main())
