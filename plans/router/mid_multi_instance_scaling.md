# Multi-Instance Scaling Plan

**Status**: 📋 Future work  
**Priority**: Medium (when scaling beyond single instance)

---

## Problem Statement

Current implementation uses in-memory state that doesn't work across multiple Cloud Run instances:
- Token blacklist (session revocation)
- Telegram link codes
- Telegram polling conflicts
- Any other in-memory caches

When scaling to multiple instances, these need shared storage (Redis, Firestore, or similar).

---

## Current Limitations

### 🔴 Token Blacklist (Session Revocation)

**Location**: `apps/api/src/core/sessions.py`

**Issue**:
- In-memory dictionary `_token_blacklist` per instance
- Revoked tokens on Instance A are still valid on Instance B
- Token revocation only works within the same instance

**Impact**: 
- Security risk: Logged-out users can still use tokens if request hits different instance
- User experience: Inconsistent logout behavior

**Current Code**:
```python
_token_blacklist: dict[str, float] = {}  # Per-instance only
```

---

### 🔴 Telegram Link Codes

**Location**: `apps/api/src/telegram/link_codes.py`

**Issue**:
- In-memory dictionary `_codes` per instance
- Code generated on Instance A may not be found on Instance B
- Link codes may fail if request routed to different instance

**Impact**:
- User experience: Telegram account linking may fail randomly
- Workaround: Cloud Run often routes to same instance (not reliable)

**Current Code**:
```python
_codes: dict[str, "LinkCode"] = {}  # Per-instance only
```

**Note in Code**:
> "In Cloud Run with multiple instances, codes may not be found if stored on a different instance. For production, consider using Redis or Firestore."

---

### 🔴 Telegram Polling Conflicts

**Location**: `apps/api/src/main.py`

**Issue**:
- Multiple instances polling Telegram API simultaneously
- Telegram API rejects concurrent polling from same bot token
- Causes startup failures and retries

**Impact**:
- Deployment issues: New instances fail to start if another is polling
- Reliability: Bot may miss updates during deployments
- Current workaround: Exponential backoff retries (not ideal)

**Current Behavior**:
- `TELEGRAM_POLLING_ENABLED=1` - Each instance tries to poll
- Conflicts detected via error messages ("conflict", "already")
- Retries with exponential backoff

**Solution**: Switch to webhook mode (one webhook URL, all instances can handle)

---

## Target Architecture

### Shared State Storage

**Option 1: Redis (Recommended)**
- Fast, low latency
- Built-in TTL support
- Pub/sub for real-time updates
- Standard choice for distributed systems

**Option 2: Firestore**
- Already in use for sessions/users
- No additional infrastructure
- Slightly higher latency than Redis
- Good for consistency with existing stack

**Option 3: Cloud Memorystore (GCP Redis)**
- Managed Redis service
- Integrated with GCP
- Higher cost but fully managed

**Recommendation**: Start with Firestore (no new infrastructure), migrate to Redis if performance becomes an issue.

---

## Implementation Plan

### Phase 1: Token Blacklist Migration

**Priority**: HIGH (Security-critical)

**Steps**:
1. Create abstract `TokenBlacklist` interface
2. Implement `FirestoreTokenBlacklist` backend
3. Implement `RedisTokenBlacklist` backend (optional, for future)
4. Update `sessions.py` to use blacklist interface
5. Add configuration: `TOKEN_BLACKLIST_BACKEND=firestore|redis|memory`
6. Keep in-memory as fallback for single-instance deployments

**Files to Modify**:
- `apps/api/src/core/sessions.py` - Replace in-memory blacklist
- `apps/api/src/db/firestore/token_blacklist.py` - New Firestore backend
- `apps/api/src/db/redis/token_blacklist.py` - New Redis backend (optional)

**Schema** (Firestore):
```
token_blacklist/
  {jti}/
    expires_at: timestamp
    revoked_at: timestamp
    user_id: string (optional, for analytics)
```

**TTL**: Use Firestore TTL or manual cleanup based on token expiration

---

### Phase 2: Telegram Link Codes Migration

**Priority**: MEDIUM (User experience)

**Steps**:
1. Create abstract `LinkCodeStore` interface
2. Implement `FirestoreLinkCodeStore` backend
3. Update `link_codes.py` to use store interface
4. Add configuration: `LINK_CODE_STORE_BACKEND=firestore|memory`
5. Keep in-memory as fallback for single-instance deployments

**Files to Modify**:
- `apps/api/src/telegram/link_codes.py` - Replace in-memory store
- `apps/api/src/db/firestore/link_codes.py` - New Firestore backend

**Schema** (Firestore):
```
link_codes/
  {code}/
    telegram_user_id: string
    telegram_username: string | null
    expires_at: timestamp
    created_at: timestamp
```

**TTL**: Use Firestore TTL (5 minutes default)

---

### Phase 3: Telegram Webhook Migration

**Priority**: HIGH (Reliability)

**Steps**:
1. Ensure webhook endpoint is stateless (already is)
2. Configure `TELEGRAM_WEBHOOK_URL` in production
3. Disable polling in production: `TELEGRAM_POLLING_ENABLED=0`
4. Update deployment scripts to set webhook URL
5. Remove polling retry logic (no longer needed)

**Files to Modify**:
- `infrastructure/ansible/deploy.yml` - Add `TELEGRAM_WEBHOOK_URL` env var
- `apps/api/src/main.py` - Document webhook as preferred mode
- `services/contextrouter/README.md` - Update documentation

**Configuration**:
```bash
TELEGRAM_WEBHOOK_URL=https://martinelli-api-xxx.run.app/webhook/telegram
TELEGRAM_POLLING_ENABLED=0  # Disable polling in production
```

**Benefits**:
- No conflicts between instances
- More reliable (Telegram pushes updates)
- Lower latency (no polling delay)
- Scales automatically with instances

---

### Phase 4: Other In-Memory State Audit

**Priority**: LOW (Preventive)

**Steps**:
1. Audit codebase for in-memory state:
   - User settings cache
   - Session state cache
   - Any other dictionaries/caches
2. Document each finding
3. Prioritize based on impact
4. Migrate as needed

**Known In-Memory State**:
- `apps/api/src/services/users.py` - `InMemoryUserSettingsStore` (already has Firestore alternative)
- Frontend `sessionStorage` - Client-side only, not an issue

---

## Implementation Details

### Token Blacklist Interface

```python
class TokenBlacklist(Protocol):
    def revoke(self, jti: str, expires_at: float) -> None:
        """Revoke a token by JWT ID."""
        ...
    
    def is_revoked(self, jti: str) -> bool:
        """Check if token is revoked."""
        ...
    
    def cleanup_expired(self) -> None:
        """Remove expired entries."""
        ...
```

### Link Code Store Interface

```python
class LinkCodeStore(Protocol):
    def store(self, code: str, telegram_user_id: str, ttl_seconds: int) -> None:
        """Store a link code."""
        ...
    
    def claim(self, code: str) -> LinkCode | None:
        """Claim and remove a link code."""
        ...
```

---

## Testing Strategy

### Unit Tests
- Test blacklist backends (Firestore, Redis, memory)
- Test link code stores (Firestore, memory)
- Test interface compatibility

### Integration Tests
- Test token revocation across instances (simulate)
- Test link code generation/claim across instances
- Test webhook handling (stateless, works across instances)

### Load Tests
- Test blacklist performance under load
- Test link code store performance
- Verify no race conditions

---

## Migration Plan

### Step 1: Deploy Firestore Backends (Zero Downtime)

1. Deploy new code with Firestore backends (disabled by default)
2. Set `TOKEN_BLACKLIST_BACKEND=memory` (keep current behavior)
3. Set `LINK_CODE_STORE_BACKEND=memory` (keep current behavior)
4. Verify deployment successful

### Step 2: Enable Firestore Backends (Gradual)

1. Enable on one instance first: `TOKEN_BLACKLIST_BACKEND=firestore`
2. Monitor for errors
3. Enable on all instances
4. Repeat for link codes

### Step 3: Switch to Webhook Mode

1. Set `TELEGRAM_WEBHOOK_URL` in production
2. Set `TELEGRAM_POLLING_ENABLED=0`
3. Deploy and verify webhook registration
4. Monitor for missed updates

### Step 4: Cleanup

1. Remove in-memory backends (or keep as fallback)
2. Remove polling retry logic
3. Update documentation

---

## Rollback Plan

**If Firestore backends fail**:
- Set `TOKEN_BLACKLIST_BACKEND=memory`
- Set `LINK_CODE_STORE_BACKEND=memory`
- System reverts to single-instance behavior

**If webhook fails**:
- Set `TELEGRAM_POLLING_ENABLED=1`
- Remove `TELEGRAM_WEBHOOK_URL`
- System reverts to polling (with conflicts)

---

## Performance Considerations

### Firestore Queries
- Use indexed queries for blacklist lookups
- Use TTL for automatic cleanup
- Batch writes for revocation operations

### Redis (Future)
- Use Redis SET with expiration
- Use Redis pub/sub for real-time revocation
- Consider Redis Cluster for high availability

### Caching Strategy
- Cache blacklist lookups (short TTL, 1-5 seconds)
- Cache link code lookups (very short TTL, 1 second)
- Invalidate cache on revocation/claim

---

## Cost Considerations

### Firestore
- Reads: $0.06 per 100k documents
- Writes: $0.18 per 100k documents
- TTL cleanup: Free (automatic)
- **Estimated**: ~$5-10/month for moderate traffic

### Redis (Cloud Memorystore)
- Basic tier: ~$30/month
- Standard tier: ~$100/month
- **Recommendation**: Start with Firestore, migrate if needed

---

## Definition of Done

- [ ] Token blacklist works across all instances
- [ ] Link codes work across all instances
- [ ] Telegram webhook configured (no polling conflicts)
- [ ] All in-memory state audited and documented
- [ ] Unit tests for all backends
- [ ] Integration tests for cross-instance behavior
- [ ] Documentation updated
- [ ] Performance benchmarks documented
- [ ] Rollback plan tested

---

## Future Enhancements

### Redis Migration
- If Firestore becomes a bottleneck, migrate to Redis
- Use Redis pub/sub for real-time revocation notifications
- Consider Redis Cluster for high availability

### Distributed Locking
- If needed for other operations, use Redis or Firestore transactions
- Example: Prevent duplicate link code generation

### Monitoring
- Add metrics for blacklist hit rate
- Add metrics for link code success/failure rate
- Alert on high revocation rates (potential security issue)

---

## Related Plans

- `done/dispatcher_security_improvements.md` - Security baseline for dispatcher flows
- `high_unified_memory_architecture.md` - Session and memory architecture alignment

---

**Created**: 2025-01-27  
**Status**: 📋 Future work  
**Priority**: Medium (when scaling beyond single instance)

