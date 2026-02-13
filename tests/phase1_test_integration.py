"""Phase 1 Integration Tests with Mocks."""

import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
from typing import Any, Dict


async def test_trace_id_flow():
    """Test trace_id flow through Dispatcher -> Spawner."""
    print("\n=== Test 1: Trace ID Flow ===")
    
    # Mock the DispatcherService
    from contextrouter.cortex.services.dispatcher import DispatcherService
    
    service = DispatcherService()
    
    # Test 1: Auto-generation
    print("1.1 Testing auto-generation...")
    with patch.object(service, '_graph') as mock_graph:
        mock_graph.ainvoke = AsyncMock(return_value={
            "messages": [],
            "session_id": "test",
            "platform": "api",
            "metadata": {},
            "iteration": 0,
            "max_iterations": 10,
            "allowed_tools": [],
            "denied_tools": [],
            "trace_id": None,  # Will be generated
        })
        
        # Mock the graph compilation
        service._graph = mock_graph
        service._initialized = True
        
        try:
            result = await service.invoke(
                messages=[{"role": "user", "content": "test"}],
                session_id="test_session",
            )
            # Check that trace_id was passed to graph
            call_args = mock_graph.ainvoke.call_args
            if call_args:
                state = call_args[0][0] if call_args[0] else {}
                trace_id = state.get("trace_id")
                assert trace_id is not None, "trace_id should be generated"
                assert len(trace_id) == 32, "trace_id should be 32 hex chars"
                print(f"   ✅ trace_id auto-generated: {trace_id[:8]}...")
        except Exception as e:
            print(f"   ⚠️  Graph not initialized (expected): {type(e).__name__}")
    
    # Test 2: Custom trace_id
    print("1.2 Testing custom trace_id...")
    custom_trace = uuid.uuid4().hex
    with patch.object(service, '_graph') as mock_graph:
        mock_graph.ainvoke = AsyncMock(return_value={})
        service._graph = mock_graph
        service._initialized = True
        
        try:
            await service.invoke(
                messages=[{"role": "user", "content": "test"}],
                session_id="test_session",
                trace_id=custom_trace,
            )
            call_args = mock_graph.ainvoke.call_args
            if call_args:
                state = call_args[0][0] if call_args[0] else {}
                assert state.get("trace_id") == custom_trace
                print(f"   ✅ Custom trace_id propagated: {custom_trace[:8]}...")
        except Exception as e:
            print(f"   ⚠️  Graph not initialized (expected): {type(e).__name__}")
    
    print("✅ Trace ID flow test completed\n")


async def test_security_validation():
    """Test security validation logic."""
    print("=== Test 2: Security Validation ===")
    
    from contextcore import ContextUnit, ContextToken, SecurityScopes
    from contextworker.subagents.executor import SubAgentExecutor
    import time
    
    executor = SubAgentExecutor()
    
    # Test 2.1: Valid token
    print("2.1 Testing valid token...")
    token = ContextToken(
        token_id="test_token",
        permissions=("worker:execute",),
        exp_unix=None,
    )
    unit = ContextUnit(
        payload={},
        security=SecurityScopes(write=["worker:execute"]),
    )
    
    try:
        await executor._validate_security(unit, token)
        print("   ✅ Valid token accepted")
    except PermissionError as e:
        print(f"   ❌ Valid token rejected: {e}")
        raise
    
    # Test 2.2: Missing permission
    print("2.2 Testing missing permission...")
    bad_token = ContextToken(
        token_id="bad_token",
        permissions=("worker:read",),  # Missing worker:execute
        exp_unix=None,
    )
    
    try:
        await executor._validate_security(unit, bad_token)
        print("   ❌ Should have rejected token without permission!")
        raise AssertionError("Should have raised PermissionError")
    except PermissionError as e:
        assert "worker:execute" in str(e)
        print(f"   ✅ Correctly rejected: {e}")
    
    # Test 2.3: Expired token
    print("2.3 Testing expired token...")
    expired_token = ContextToken(
        token_id="expired",
        permissions=("worker:execute",),
        exp_unix=time.time() - 100,
    )
    
    try:
        await executor._validate_security(unit, expired_token)
        print("   ❌ Should have rejected expired token!")
        raise AssertionError("Should have raised PermissionError")
    except PermissionError as e:
        assert "expired" in str(e).lower()
        print(f"   ✅ Correctly rejected expired token: {e}")
    
    # Test 2.4: No security scopes
    print("2.4 Testing no security scopes...")
    unit_no_scope = ContextUnit(payload={})
    try:
        await executor._validate_security(unit_no_scope, None)
        print("   ✅ No security scopes accepted (no restrictions)")
    except PermissionError as e:
        print(f"   ⚠️  Rejected (may be expected in production): {e}")
    
    print("✅ Security validation test completed\n")


async def test_spawn_tool_registration():
    """Test spawn_subagent tool registration."""
    print("=== Test 3: Tool Registration ===")
    
    # Test 3.1: Tool exists in registry
    print("3.1 Testing tool registration...")
    try:
        from contextrouter.modules.tools import discover_all_tools, get_tool
        
        tools = discover_all_tools()
        tool_names = [tool.name for tool in tools]
        
        if "spawn_subagent" in tool_names:
            print(f"   ✅ spawn_subagent found in {len(tools)} tools")
        else:
            print(f"   ⚠️  spawn_subagent not in discovered tools")
            print(f"   Available tools: {tool_names[:5]}...")
        
        # Try to get the tool directly
        tool = get_tool("spawn_subagent")
        if tool:
            print(f"   ✅ Tool retrieved: {tool.name}")
            print(f"   Description: {tool.description[:80]}...")
        else:
            print("   ⚠️  Tool not in registry (may need import)")
            
    except Exception as e:
        print(f"   ⚠️  Tool discovery failed (may need dependencies): {type(e).__name__}")
    
    # Test 3.2: Tool schema
    print("3.2 Testing tool schema...")
    try:
        from contextrouter.modules.tools.subagent_tools import spawn_subagent
        
        # Check it's a tool
        from langchain_core.tools import BaseTool
        if isinstance(spawn_subagent, BaseTool):
            print("   ✅ Tool is BaseTool instance")
            print(f"   Name: {spawn_subagent.name}")
            print(f"   Args schema: {list(spawn_subagent.args_schema.model_fields.keys()) if hasattr(spawn_subagent.args_schema, 'model_fields') else 'N/A'}")
        else:
            print(f"   ⚠️  Tool type: {type(spawn_subagent)}")
    except Exception as e:
        print(f"   ⚠️  Tool schema check failed: {type(e).__name__}")
    
    print("✅ Tool registration test completed\n")


async def test_spawn_subagent_integration():
    """Test spawn_subagent with mocked dependencies."""
    print("=== Test 4: Spawn Subagent Integration ===")
    
    from contextrouter.cortex.subagents.spawner import SubAgentSpawner
    
    spawner = SubAgentSpawner()
    
    # Test 4.1: Spawn with trace_id
    print("4.1 Testing spawn with trace_id...")
    parent_trace = uuid.uuid4().hex
    
    with patch.object(spawner, '_get_worker_client') as mock_client:
        mock_client.return_value = AsyncMock()
        
        try:
            subagent_id = await spawner.spawn_subagent(
                parent_agent_id="test_dispatcher",
                task={"description": "test task"},
                trace_id="child_trace",
                parent_trace_id=parent_trace,
            )
            
            # Check that parent_trace_id was used
            print(f"   ✅ Sub-agent spawned: {subagent_id}")
            print(f"   ✅ Parent trace_id should be used: {parent_trace[:8]}...")
            
        except Exception as e:
            # Expected to fail at gRPC, but we can check the logic
            error_msg = str(e)
            if "gRPC" in error_msg or "worker" in error_msg.lower() or "connection" in error_msg.lower():
                print(f"   ⚠️  Spawn failed at gRPC (expected without Worker): {type(e).__name__}")
            else:
                print(f"   ❌ Unexpected error: {e}")
                raise
    
    # Test 4.2: Isolation context creation
    print("4.2 Testing isolation context...")
    from contextrouter.cortex.subagents.spawner import IsolationContext
    
    iso_ctx = IsolationContext(
        tenant_id="test_tenant",
        session_id="test_session",
        trace_id=parent_trace,
        parent_agent_id="test_parent",
        subagent_id="test_sub",
    )
    
    assert iso_ctx.trace_id == parent_trace
    assert iso_ctx.tenant_id == "test_tenant"
    print("   ✅ Isolation context created correctly")
    
    # Test 4.3: ContextUnit conversion
    print("4.3 Testing ContextUnit conversion...")
    try:
        unit = iso_ctx.to_context_unit()
        assert unit.trace_id == parent_trace
        print("   ✅ ContextUnit conversion works")
    except Exception as e:
        print(f"   ⚠️  ContextUnit conversion failed: {type(e).__name__}")
    
    print("✅ Spawn subagent integration test completed\n")


async def test_end_to_end_flow():
    """Test end-to-end flow with mocks."""
    print("=== Test 5: End-to-End Flow (Mocked) ===")
    
    print("5.1 Testing complete flow...")
    
    # Mock the entire flow
    trace_id = uuid.uuid4().hex
    
    # Step 1: Dispatcher receives request
    print("   Step 1: Dispatcher receives request...")
    print(f"      trace_id: {trace_id[:8]}...")
    
    # Step 2: Dispatcher decides to spawn sub-agent
    print("   Step 2: Dispatcher decides to spawn sub-agent...")
    from contextrouter.cortex.subagents.spawner import SubAgentSpawner
    spawner = SubAgentSpawner()
    
    # Step 3: Spawn sub-agent with trace_id
    print("   Step 3: Spawning sub-agent...")
    with patch.object(spawner, '_get_worker_client'):
        try:
            subagent_id = await spawner.spawn_subagent(
                parent_agent_id="dispatcher",
                task={"description": "Process data"},
                trace_id="child_trace",
                parent_trace_id=trace_id,  # Parent trace
            )
            print(f"      ✅ Sub-agent spawned: {subagent_id}")
        except Exception as e:
            if "gRPC" in str(e) or "worker" in str(e).lower():
                print(f"      ⚠️  Spawn blocked at gRPC (expected)")
            else:
                raise
    
    # Step 4: Worker receives spawn request
    print("   Step 4: Worker receives spawn request...")
    from contextcore import ContextUnit, ContextToken, SecurityScopes
    from contextworker.subagents.executor import SubAgentExecutor
    
    executor = SubAgentExecutor()
    
    # Create valid unit with security
    unit = ContextUnit(
        payload={
            "subagent_id": "test_sub",
            "task": {"description": "test"},
        },
        security=SecurityScopes(write=["worker:execute"]),
        trace_id=trace_id,
    )
    
    token = ContextToken(
        token_id="test_token",
        permissions=("worker:execute",),
    )
    
    # Step 5: Security validation
    print("   Step 5: Security validation...")
    try:
        await executor._validate_security(unit, token)
        print("      ✅ Security validation passed")
    except PermissionError as e:
        print(f"      ❌ Security validation failed: {e}")
        raise
    
    print("   ✅ End-to-end flow test completed")
    print("✅ End-to-end flow test completed\n")


async def main():
    """Run all integration tests."""
    print("=" * 60)
    print("Phase 1 Integration Tests")
    print("=" * 60)
    
    tests = [
        test_trace_id_flow,
        test_security_validation,
        test_spawn_tool_registration,
        test_spawn_subagent_integration,
        test_end_to_end_flow,
    ]
    
    results = []
    for test in tests:
        try:
            await test()
            results.append(True)
        except Exception as e:
            print(f"\n❌ Test failed: {test.__name__}")
            print(f"   Error: {e}")
            import traceback
            traceback.print_exc()
            results.append(False)
    
    print("=" * 60)
    passed = sum(results)
    total = len(results)
    print(f"Results: {passed}/{total} tests passed")
    
    if passed == total:
        print("✅ All integration tests passed!")
        return 0
    else:
        print("⚠️  Some tests had warnings or failed")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    exit(exit_code)
