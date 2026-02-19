# GAP-3: Router — відсутній gRPC Permission Interceptor

**Статус:** ✅ ЗАКРИТО (раніше зафіксовано як GAP, фактично вже реалізовано)  
**Пріоритет:** High  
**Сервіс:** ContextRouter  

## Проблема (як було зафіксовано)

GAP фіксував що Router не має gRPC-рівневого interceptor'а і перевіряє лише `dispatcher_access` вручну в коді — без єдиного місця де всі RPC методи перевіряються.

## Поточний стан — ЗАКРИТО

Аудит виявив що interceptor вже **реалізований і підключений**:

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
interceptors.append(RouterPermissionInterceptor())  # ✅ підключено
server = grpc.aio.server(interceptors=interceptors)
```

`RouterPermissionInterceptor` делегує до `contextcore.security.ServicePermissionInterceptor` — уніфікованої логіки перевірки токенів для всіх сервісів.

## Що ще перевірити (Open Items)

- [ ] Переконатись що `SECURITY_ENFORCEMENT=enforce` виставлено в Ansible після всіх GAPs закрито
- [ ] Тест: спробувати ExecuteDispatcher без `tools:dispatch:*` пермішена → має отримати PERMISSION_DENIED
- [ ] Аудит: чи всі нові RPC методи що додаються до RouterService автоматично потрапляють в `RPC_PERMISSION_MAP`

## Уроки

GAP не варто закривати без перевірки — статус GAP був зафіксований до того як `interceptors.py` був написаний. Варто мати автоматичний тест що перевіряє що всі методи proto є в `RPC_PERMISSION_MAP`.
