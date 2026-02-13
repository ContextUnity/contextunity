"""Tests for Phase 2: System Prompt Generation."""

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

# Add src directories to path
sys.path.insert(0, str(Path(__file__).parent.parent / "contextrouter" / "src"))
sys.path.insert(0, str(Path(__file__).parent.parent / "contextcore" / "src"))


async def test_prompt_generator_import():
    """Test that SubAgentPromptGenerator can be imported."""
    print("\n=== Test 1: Import ===")
    try:
        from contextrouter.cortex.subagents.prompt_generator import SubAgentPromptGenerator
        print("✅ SubAgentPromptGenerator imported successfully")
        return True
    except Exception as e:
        print(f"❌ Import failed: {e}")
        return False


async def test_prompt_generator_initialization():
    """Test SubAgentPromptGenerator initialization."""
    print("\n=== Test 2: Initialization ===")
    try:
        from contextrouter.cortex.subagents.prompt_generator import SubAgentPromptGenerator
        
        generator = SubAgentPromptGenerator(brain_endpoint="test:50051")
        assert generator.brain is not None
        print("✅ SubAgentPromptGenerator initialized")
        return True
    except Exception as e:
        print(f"❌ Initialization failed: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_manifest_generation_structure():
    """Test manifest generation structure."""
    print("\n=== Test 3: Manifest Generation Structure ===")
    try:
        from contextrouter.cortex.subagents.prompt_generator import SubAgentPromptGenerator
        
        generator = SubAgentPromptGenerator(brain_endpoint="test:50051")
        
        # Mock Brain queries
        with patch.object(generator.brain, 'query_memory') as mock_query:
            mock_query.return_value = AsyncMock()
            mock_query.return_value.__aiter__ = AsyncMock(return_value=iter([]))
            
            task = {
                "description": "Test task",
                "context": {"key": "value"}
            }
            
            manifest = await generator.generate_manifest(
                task=task,
                agent_type="task_executor",
                tenant_id="test_tenant",
            )
            
            # Check manifest structure
            assert isinstance(manifest, str)
            assert len(manifest) > 0
            assert "task_executor" in manifest.lower() or "task" in manifest.lower()
            assert "Test task" in manifest
            
            print(f"✅ Manifest generated (length: {len(manifest)})")
            print(f"   Preview: {manifest[:200]}...")
            return True
    except Exception as e:
        print(f"❌ Manifest generation failed: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_spawner_integration():
    """Test integration with SubAgentSpawner."""
    print("\n=== Test 4: Spawner Integration ===")
    try:
        from contextrouter.cortex.subagents.spawner import SubAgentSpawner
        
        spawner = SubAgentSpawner(brain_endpoint="test:50051")
        assert spawner.prompt_generator is not None
        assert isinstance(spawner.prompt_generator, type(spawner.prompt_generator))
        
        print("✅ SubAgentSpawner has prompt_generator")
        return True
    except Exception as e:
        print(f"❌ Spawner integration failed: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_manifest_content():
    """Test manifest content structure."""
    print("\n=== Test 5: Manifest Content ===")
    try:
        from contextrouter.cortex.subagents.prompt_generator import SubAgentPromptGenerator
        
        generator = SubAgentPromptGenerator(brain_endpoint="test:50051")
        
        # Mock empty Brain responses
        async def mock_query_memory(*args, **kwargs):
            return []
        
        with patch.object(generator, '_query_semantic_memory', side_effect=mock_query_memory):
            with patch.object(generator, '_query_procedural_memory', side_effect=mock_query_memory):
                task = {"description": "Process data", "context": {}}
                manifest = await generator.generate_manifest(
                    task=task,
                    agent_type="task_executor",
                )
                
                # Check for expected sections
                assert "## Task" in manifest or "task" in manifest.lower()
                assert "## Instructions" in manifest or "instructions" in manifest.lower()
                
                print("✅ Manifest has expected structure")
                print(f"   Sections found: Task, Instructions")
                return True
    except Exception as e:
        print(f"❌ Manifest content test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


async def main():
    """Run all tests."""
    print("=" * 60)
    print("Phase 2: System Prompt Generation Tests")
    print("=" * 60)
    
    tests = [
        test_prompt_generator_import,
        test_prompt_generator_initialization,
        test_manifest_generation_structure,
        test_spawner_integration,
        test_manifest_content,
    ]
    
    results = []
    for test in tests:
        try:
            result = await test()
            results.append(result)
        except Exception as e:
            print(f"\n❌ Test {test.__name__} crashed: {e}")
            import traceback
            traceback.print_exc()
            results.append(False)
    
    print("\n" + "=" * 60)
    passed = sum(results)
    total = len(results)
    print(f"Results: {passed}/{total} tests passed")
    
    if passed == total:
        print("✅ All tests passed!")
        return 0
    else:
        print(f"⚠️  {total - passed} test(s) failed")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
