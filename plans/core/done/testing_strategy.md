# ContextUnity Core Testing Strategy

## Overview
Comprehensive testing strategy for contextunity.core to ensure reliability, performance, and correctness of the core ContextUnity protocol implementation.

## Current Test Coverage

### Unit Tests ✅
- **71 tests** covering all major components
- `test_config.py`: SharedConfig and environment loading (12 tests)
- `test_logging.py`: Logging utilities and formatters (21 tests)
- `test_sdk.py`: ContextUnit, CotStep, UnitMetrics, SecurityScopes (15 tests)
- `test_tokens.py`: ContextToken and TokenBuilder (23 tests)
- `test_protobuf.py`: Protobuf serialization/deserialization (new)
- `test_error_handling.py`: Error cases and edge cases (new)

### Test Quality Score: 8/10

## Planned Improvements

### 1. Integration Tests 🔄

**Goal**: Test full ContextUnit lifecycle and cross-component interactions.

**Tests to Add:**
- **ContextUnit Workflow**: Create → Transform → Serialize → Deserialize → Verify
- **Token + Unit Integration**: Token creation → Unit access verification → Permission checks
- **Logging + ContextUnit**: Logger with trace_id → Unit processing → Log verification
- **Config + Logging**: Environment config → Logging setup → Service initialization

**Example Integration Test:**
```python
def test_full_contextunit_lifecycle():
    """Test complete ContextUnit workflow."""
    # 1. Create unit with token
    builder = TokenBuilder()
    token = builder.mint_root(
        user_ctx={"user_id": "test"},
        permissions=["read:data", "write:data"],
        ttl_s=3600,
    )

    # 2. Create unit with security scopes
    unit = ContextUnit(
        payload={"content": "test"},
        security=SecurityScopes(read=["read:data"], write=["write:data"]),
    )

    # 3. Verify access
    builder.verify_unit_access(token, unit, operation="read")

    # 4. Serialize to protobuf
    unit_pb = unit.to_protobuf(contextunit_pb2)

    # 5. Deserialize back
    restored = ContextUnit.from_protobuf(unit_pb)

    # 6. Verify integrity
    assert restored.payload == unit.payload
    assert restored.security.read == unit.security.read
```

**Priority**: High
**Estimated Effort**: 2-3 days

### 2. Performance Tests ⚡

**Goal**: Ensure contextunity.core operations are performant under load.

**Tests to Add:**
- **Token Operations**: Benchmark `mint_root()`, `attenuate()`, `verify()` with various permission counts
- **Protobuf Conversion**: Benchmark `to_protobuf()` and `from_protobuf()` with different payload sizes
- **Logging Performance**: Benchmark structured logging with/without secret redaction
- **Security Scope Checks**: Benchmark `can_read()` and `can_write()` with large permission lists

**Example Performance Test:**
```python
import time
import pytest

def test_token_operations_performance(benchmark):
    """Benchmark token operations."""
    builder = TokenBuilder()

    def mint_and_verify():
        token = builder.mint_root(
            user_ctx={},
            permissions=["read:data", "write:data"],
            ttl_s=3600,
        )
        builder.verify(token, required_permission="read:data")

    # Run benchmark
    result = benchmark(mint_and_verify)
    assert result < 0.001  # Should be < 1ms
```

**Metrics to Track:**
- Token minting: < 1ms
- Token verification: < 0.5ms
- Protobuf conversion: < 2ms for typical payloads
- Logging (with redaction): < 0.5ms per log entry

**Priority**: Medium
**Estimated Effort**: 2-3 days

### 3. Error Handling Tests ✅ (Added)

**Goal**: Ensure robust error handling for edge cases and invalid inputs.

**Tests Added:**
- Invalid UUID handling
- Empty/null payload handling
- Token expiration edge cases
- Invalid permission strings
- Invalid operation types
- Empty security scopes
- Negative TTL values
- Multiple secret patterns in redaction

**Priority**: High
**Status**: ✅ Completed

### 4. Protobuf Tests ✅ (Added)

**Goal**: Ensure reliable serialization/deserialization of ContextUnit.

**Tests Added:**
- Basic conversion (to/from protobuf)
- Provenance preservation
- Chain of thought preservation
- Security scopes preservation
- Metrics preservation
- Round-trip conversion
- Empty payload handling
- Nested payload structures

**Priority**: High
**Status**: ✅ Completed

## Test Infrastructure

### Tools
- **pytest**: Test framework
- **pytest-asyncio**: Async test support
- **pytest-benchmark**: Performance testing (to be added)
- **pytest-cov**: Coverage reporting (to be added)

### Configuration
- Test configuration in `pyproject.toml`
- Test paths: `tests/`
- Coverage target: 90%+

## Implementation Plan

### Phase 1: Foundation ✅
- [x] Unit tests for all components
- [x] Protobuf conversion tests
- [x] Error handling tests
- [x] Documentation updates

### Phase 2: Integration (Next)
- [x] Full ContextUnit lifecycle tests (Moved to `unity` plans)
- [x] Token + Unit integration tests (Moved to `unity` plans)
- [x] Logging + ContextUnit integration tests (Moved to `unity` plans)
- [x] Config + Service initialization tests (Moved to `unity` plans)

### Phase 3: Performance (Future)
- [x] Token operations benchmarks (Dismissed)
- [x] Protobuf conversion benchmarks (Dismissed)
- [x] Logging performance tests (Dismissed)
- [x] Memory footprint checks (Dismissed)
- [x] Concurrency and state isolation verification (Moved to `unity` plans)

### Phase 4: Advanced (Future)
- [ ] Load testing with concurrent operations
- [ ] Memory leak detection
- [ ] Stress testing with large payloads
- [ ] Fuzzing for invalid inputs

## Success Criteria

- **Coverage**: > 90% code coverage
- **Performance**: All operations < 5ms for typical use cases
- **Reliability**: 100% test pass rate
- **Documentation**: All public APIs have test examples

## Timeline

- **Q1 2026**: Complete integration tests
- **Q2 2026**: Add performance benchmarks
- **Q3 2026**: Advanced testing (load, stress, fuzzing)
