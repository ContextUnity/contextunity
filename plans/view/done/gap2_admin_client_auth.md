# GAP-2: ContextView — Admin Client without Authentication

**Status:** ✅ CLOSED (2026-02-20)
**Priority:** High
**Service:** ContextView

## Problem

`contextunity/api/admin_client.py` opened a gRPC connection with the Admin API without passing `ContextToken` in the metadata. This meant that Brain couldn't verify who was sending requests — all Admin calls were anonymous.

### What was incorrect

```python
# ❌ BEFORE
class AdminClient:
    def __init__(self, endpoint: str, mode: str = "grpc"):
        ...

    async def _ensure_connected(self):
        # Without token, without TLS-aware channel
        self._channel = grpc.aio.insecure_channel(self.endpoint)

    async def get_service_health(self):
        await self._ensure_connected()
        response = await self._stub.GetServiceHealth(unit.to_protobuf())  # no metadata
```

Additionally in `tasks.py` and `notification_handler.py` AdminClient was instantiated without a token:
```python
admin = AdminClient(endpoint=..., mode="grpc")
```

## Solution (Implemented)

### 1. `contextunity/api/admin_client.py`
- Replaced `grpc.aio.insecure_channel` → `create_channel()` (TLS-aware via `GRPC_TLS_ENABLED`)
- Added `token=None` parameter in `__init__`
- Added `_metadata()` helper that generates gRPC metadata with the token
- All 25 RPC calls updated: `stub.Xxx(unit.to_protobuf(), metadata=self._metadata())`

### 2. `contextunity/api/admin_token.py` (new file)
Service token modeled after `Worker/brain_token.py`:
```python
@lru_cache(maxsize=1)
def get_view_admin_token() -> ContextToken:
    return ContextToken(
        token_id="view-admin-service",
        permissions=(
            Permissions.BRAIN_READ,
            Permissions.TRACE_READ,
            Permissions.ADMIN_READ,
        ),
    )
```

### 3. Calling locations updated
- `contextunity/tasks.py` — both instances of `AdminClient()` now receive `token=get_view_admin_token()`
- `contextunity/monitoring/notification_handler.py` — same change

## Link to Security Model

Three-Layer:
- **Layer A** (`allowed_tenants`): View token is not tenant-restricted (admin-level)
- **Layer B** (`permissions`): `brain:read`, `trace:read`, `admin:read` — strictly read-only
- **Layer C**: not applicable (Brain, not Router)

## Modified Files

| File | Change |
|------|-------|
| `services/contextview/src/contextunity/api/admin_client.py` | TLS-aware channel + token metadata |
| `services/contextview/src/contextunity/api/admin_token.py` | New: service token for View |
| `services/contextview/src/contextunity/tasks.py` | Passed token to client |
| `services/contextview/src/contextunity/monitoring/notification_handler.py` | Passed token to client |
