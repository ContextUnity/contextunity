"""Test Phase 1: spawn_subagent Tool."""

import asyncio
from contextrouter.modules.tools import discover_all_tools, get_tool


def test_tool_registration():
    """Test that spawn_subagent tool is registered."""
    tools = discover_all_tools()
    tool_names = [tool.name for tool in tools]

    assert "spawn_subagent" in tool_names, "spawn_subagent tool should be registered"
    print(f"✅ spawn_subagent tool found in {len(tools)} total tools")

    # Get the tool
    tool = get_tool("spawn_subagent")
    assert tool is not None, "spawn_subagent tool should be retrievable"
    print(f"✅ spawn_subagent tool retrieved: {tool.name}")


def test_tool_schema():
    """Test that spawn_subagent tool has correct schema."""
    tool = get_tool("spawn_subagent")

    assert tool is not None, "Tool should exist"

    # Check tool description
    assert "spawn" in tool.description.lower(), "Tool description should mention spawn"
    assert (
        "sub-agent" in tool.description.lower()
        or "subagent" in tool.description.lower()
    ), "Tool description should mention sub-agent"

    print("✅ Tool schema valid:")
    print(f"   Name: {tool.name}")
    print(f"   Description: {tool.description[:100]}...")


async def test_tool_call():
    """Test calling spawn_subagent tool (will fail at gRPC, but tool should be callable)."""
    tool = get_tool("spawn_subagent")

    assert tool is not None, "Tool should exist"

    # Try to call the tool
    try:
        result = await tool.ainvoke(
            {
                "task": {"description": "Test task", "data": {"test": "value"}},
                "agent_type": "task_executor",
                "strategy": "sequential",
            }
        )

        # Should return a result (even if spawn fails)
        assert "subagent_id" in result or "status" in result, (
            "Tool should return result"
        )
        print(f"✅ Tool call succeeded: {result.get('status', 'unknown')}")

    except Exception as e:
        # Expected to fail at gRPC call to Worker
        error_type = type(e).__name__
        if (
            "gRPC" in str(e)
            or "connection" in str(e).lower()
            or "worker" in str(e).lower()
        ):
            print(f"⚠️  Tool call failed at gRPC (expected): {error_type}")
            print("   This is expected if Worker is not running")
        else:
            print(f"❌ Tool call failed unexpectedly: {e}")
            raise


if __name__ == "__main__":
    print("=== Testing Phase 1: spawn_subagent Tool ===\n")

    test_tool_registration()
    test_tool_schema()
    asyncio.run(test_tool_call())

    print("\n✅ spawn_subagent tool tests completed!")
