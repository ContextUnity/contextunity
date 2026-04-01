# GAP-3: Router — Missing gRPC Permission Interceptor

**Status:** ✅ CLOSED (previously recorded as a GAP, actually already implemented)
**Priority:** High
**Service:** ContextRouter

## Problem (as recorded)

The GAP recorded that the Router lacked a gRPC-level interceptor and only checked `dispatcher_access` manually in code — without a central place where all RPC methods are verified.

## Current State — CLOSED

The audit revealed that the interceptor is **already implemented and connected**:

### `contextrouter/service/interceptors.py`

```python
RPC_PERMISSION_MAP = {
    "ExecuteAgent": Permissions.ROUTER_INVOKE,
    "StreamAgent": Permissions.ROUTER_INVOKE,
    "ExecuteDispatcher": Permissions.DISPATCHER_EXECUTE,
    "StreamDispatcher": Permissions.DISPATCHER_EXECUTE,
    "RegisterTools": Permissions.TOOLS_REGISTER,
    "DeregisterTools": Permissions.TOOLS_REGISTER,
    "ToolExecutorStream": Permissions.TOOLS_REGISTER,
}

class RouterPermissionInterceptor(ServicePermissionInterceptor):
    ...
```

### `contextrouter/service/server.py`

```python
interceptors = list(get_security_interceptors())
interceptors.append(RouterPermissionInterceptor())  # ✅ connected
server = grpc.aio.server(interceptors=interceptors)
```

`RouterPermissionInterceptor` delegates to `contextcore.security.ServicePermissionInterceptor` — the unified token verification logic for all services.

## What Else To Check (Open Items)

- [x] Security is always enforced by default (no SECURITY_ENFORCEMENT var needed).
- [ ] Test: try ExecuteDispatcher without `tools:dispatch:*` permission → should get PERMISSION_DENIED
- [ ] Audit: ensure all new RPC methods added to RouterService automatically get placed in `RPC_PERMISSION_MAP`

## Lessons

A GAP shouldn't be closed without verification — the GAP status was recorded before `interceptors.py` was written. It is worth having an automated test that checks if all proto methods exist in `RPC_PERMISSION_MAP`.
