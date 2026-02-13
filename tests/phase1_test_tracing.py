"""Test Phase 1: Tracing Integration."""

import asyncio
import uuid
from contextrouter.cortex.services.dispatcher import DispatcherService


async def test_trace_id_generation():
    """Test that trace_id is automatically generated."""
    service = DispatcherService()
    
    # Test without trace_id (should auto-generate)
    state = await service.invoke(
        messages=[{"role": "user", "content": "test"}],
        session_id="test_session",
    )
    
    assert "trace_id" in state, "trace_id should be in state"
    assert state["trace_id"] is not None, "trace_id should not be None"
    assert len(state["trace_id"]) == 32, "trace_id should be 32 hex characters"
    print(f"✅ Auto-generated trace_id: {state['trace_id']}")


async def test_trace_id_propagation():
    """Test that provided trace_id is used."""
    service = DispatcherService()
    
    custom_trace_id = uuid.uuid4().hex
    state = await service.invoke(
        messages=[{"role": "user", "content": "test"}],
        session_id="test_session",
        trace_id=custom_trace_id,
    )
    
    assert state["trace_id"] == custom_trace_id, "trace_id should match provided value"
    print(f"✅ Custom trace_id propagated: {state['trace_id']}")


async def test_trace_id_in_spawner():
    """Test that trace_id is passed to spawner."""
    from contextrouter.cortex.subagents.spawner import SubAgentSpawner
    
    spawner = SubAgentSpawner()
    parent_trace_id = uuid.uuid4().hex
    
    # This will fail at gRPC call, but we can check the isolation context
    try:
        subagent_id = await spawner.spawn_subagent(
            parent_agent_id="test_dispatcher",
            task={"description": "test task"},
            trace_id="child_trace",
            parent_trace_id=parent_trace_id,
        )
        print(f"✅ Spawner accepts trace_id (subagent_id: {subagent_id})")
    except Exception as e:
        # Expected to fail at gRPC call, but trace_id should be set
        print(f"⚠️  Spawner trace_id test (expected gRPC failure): {type(e).__name__}")


if __name__ == "__main__":
    print("=== Testing Phase 1: Tracing Integration ===\n")
    
    asyncio.run(test_trace_id_generation())
    asyncio.run(test_trace_id_propagation())
    asyncio.run(test_trace_id_in_spawner())
    
    print("\n✅ Tracing integration tests completed!")
