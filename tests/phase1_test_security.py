"""Test Phase 1: ContextToken Security in Worker."""

import asyncio
from contextcore import ContextUnit, ContextToken, SecurityScopes
from contextworker.subagents.executor import SubAgentExecutor
from contextworker.subagents.isolation import IsolationContext


async def test_security_validation_with_token():
    """Test security validation with valid token."""
    executor = SubAgentExecutor()
    
    # Create valid token with worker:execute permission
    token = ContextToken(
        token_id="test_token_123",
        permissions=("worker:execute", "worker:read"),
        exp_unix=None,  # No expiration
    )
    
    # Create ContextUnit with security scopes
    unit = ContextUnit(
        payload={"task": "test"},
        security=SecurityScopes(
            read=["worker:read"],
            write=["worker:execute"],
        ),
    )
    
    isolation_context = IsolationContext(
        tenant_id="test_tenant",
        session_id="test_session",
        trace_id="test_trace",
        parent_agent_id="test_parent",
        subagent_id="test_subagent",
    )
    
    # Should not raise PermissionError
    try:
        await executor._validate_security(unit, token)
        print("✅ Security validation passed with valid token")
    except PermissionError as e:
        print(f"❌ Security validation failed: {e}")
        raise


async def test_security_validation_without_permission():
    """Test security validation fails without worker:execute permission."""
    executor = SubAgentExecutor()
    
    # Create token WITHOUT worker:execute permission
    token = ContextToken(
        token_id="test_token_123",
        permissions=("worker:read",),  # Missing worker:execute
        exp_unix=None,
    )
    
    unit = ContextUnit(
        payload={"task": "test"},
        security=SecurityScopes(
            read=["worker:read"],
            write=["worker:execute"],
        ),
    )
    
    # Should raise PermissionError
    try:
        await executor._validate_security(unit, token)
        print("❌ Security validation should have failed!")
        raise AssertionError("Should have raised PermissionError")
    except PermissionError as e:
        assert "worker:execute" in str(e), "Error should mention worker:execute"
        print(f"✅ Security validation correctly rejected token: {e}")


async def test_security_validation_expired_token():
    """Test security validation fails with expired token."""
    import time
    
    executor = SubAgentExecutor()
    
    # Create expired token
    token = ContextToken(
        token_id="test_token_123",
        permissions=("worker:execute",),
        exp_unix=time.time() - 100,  # Expired 100 seconds ago
    )
    
    unit = ContextUnit(
        payload={"task": "test"},
    )
    
    # Should raise PermissionError
    try:
        await executor._validate_security(unit, token)
        print("❌ Security validation should have failed for expired token!")
        raise AssertionError("Should have raised PermissionError")
    except PermissionError as e:
        assert "expired" in str(e).lower(), "Error should mention expiration"
        print(f"✅ Security validation correctly rejected expired token: {e}")


async def test_security_validation_no_security_scopes():
    """Test security validation passes when no security scopes."""
    executor = SubAgentExecutor()
    
    # Create unit without security scopes
    unit = ContextUnit(
        payload={"task": "test"},
        # No security scopes
    )
    
    # Should pass (no restrictions)
    try:
        await executor._validate_security(unit, None)
        print("✅ Security validation passed with no security scopes")
    except PermissionError as e:
        print(f"❌ Security validation failed unexpectedly: {e}")
        raise


if __name__ == "__main__":
    print("=== Testing Phase 1: ContextToken Security ===\n")
    
    asyncio.run(test_security_validation_with_token())
    asyncio.run(test_security_validation_without_permission())
    asyncio.run(test_security_validation_expired_token())
    asyncio.run(test_security_validation_no_security_scopes())
    
    print("\n✅ Security validation tests completed!")
