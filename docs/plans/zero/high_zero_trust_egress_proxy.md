# ContextZero as Zero-Trust Egress Proxy

## source

Enterprise egress control for external API calls via ContextZero + ContextShield.

## summary

Transform ContextZero from a PII-only privacy proxy into a universal zero-trust egress gateway. In Enterprise mode, all outbound HTTP calls to external APIs (Telegram, Slack, Twilio, etc.) flow through ContextZero, which:
1. Optionally anonymizes PII in the request payload.
2. Fetches a short-lived API key from ContextShield's vault (permission-checked, audit-logged).
3. Executes the HTTP request to the external service.
4. Wipes the API key from RAM immediately after use.
5. Optionally deanonymizes the response before returning it to Router.

**No API keys ever enter ContextRouter's process.** Router only emits a tool-call shell with `anonymize_enabled` and `audit_enabled` metadata flags.

## architecture

```
┌──────────────────────────────────────────────────────────────────────────────┐
│  ContextRouter (AI Gateway)                                                  │
│                                                                              │
│  Dispatcher Graph                                                            │
│  ┌────────────┐      ┌────────────────┐      ┌──────────────────────────┐   │
│  │ LLM Node   │ ──── │ Tool Decision  │ ──── │ emit Tool Shell          │   │
│  │ (decides   │      │ (select tool)  │      │ {tool: "send_telegram",  │   │
│  │  action)   │      │                │      │  args: {chat_id, text},  │   │
│  └────────────┘      └────────────────┘      │  meta: {anonymize: true, │   │
│                                               │         audit: true}}    │   │
│                                               └───────────┬──────────────┘   │
│                                                           │                  │
│                                          gRPC: Zero.Egress│                  │
└──────────────────────────────────────────┬───────────────────────────────────┘
                                           │
┌──────────────────────────────────────────▼───────────────────────────────────┐
│  ContextZero (Privacy + Egress Proxy)                                        │
│                                                                              │
│  Egress Pipeline (LangGraph extension of existing privacy graph):            │
│                                                                              │
│  session_init ─→ anonymize_payload (if meta.anonymize_enabled) ──────────┐   │
│                                                                          │   │
│          ┌───────────────────────────────────────────────────────────────┘   │
│          │                                                                   │
│          ▼                                                                   │
│  fetch_secret ──→ execute_http ──→ wipe_secret ──→ deanonymize_response     │
│  (gRPC to Shield)  (httpx POST)    (overwrite in    (if anonymized)          │
│                                     RAM + gc)                                │
│          │                   │                                               │
│          │ on error          │ on error                                      │
│          ▼                   ▼                                               │
│       audit_and_abort    audit_and_abort                                     │
│                                                                              │
│                          ┌───────────────────────────────────┐              │
│                          │ audit_node (always, logs to Brain │              │
│                          │ + sends RecordAudit to Shield)    │              │
│                          └────────────────┬──────────────────┘              │
│                                           │                                  │
│                          session_cleanup ──┘──→ END                          │
└──────────────────────────────────────────────────────────────────────────────┘
                     │
                     │ gRPC: Shield.GetSecret (permission-checked)
                     │ gRPC: Shield.RecordAudit (audit trail)
                     ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  ContextShield (Security Authority)                                          │
│                                                                              │
│  ┌─────────────────┐  ┌──────────────────┐  ┌──────────────────────────┐   │
│  │ ShieldPermission │  │ SecretsHandler   │  │ AuditTrail               │   │
│  │ Interceptor      │  │ (GetSecret RPC)  │  │ (RecordAudit RPC)        │   │
│  │ check:           │  │                  │  │                          │   │
│  │ shield:secrets:  │  │ path format:     │  │ event_type:              │   │
│  │ read             │  │ {tenant}/api_keys│  │ egress.api_call          │   │
│  │                  │  │ /{provider}      │  │ egress.secret_fetch      │   │
│  └─────────────────┘  └──────────────────┘  └──────────────────────────┘   │
│                                                                              │
│  Secret backends: EnvStore (dev) | VaultStore (prod) | KMSStore (cloud)     │
└──────────────────────────────────────────────────────────────────────────────┘
```

### Data flow (sequence)

```
Router                    Zero                        Shield               External API
  │                        │                            │                       │
  │  1. EgressRequest      │                            │                       │
  │  (ContextUnit with     │                            │                       │
  │   tool_name, args,     │                            │                       │
  │   meta.anonymize,      │                            │                       │
  │   meta.audit)          │                            │                       │
  │──────gRPC Egress──────▸│                            │                       │
  │                        │                            │                       │
  │                        │ 2. anonymize payload       │                       │
  │                        │    (if meta.anonymize)     │                       │
  │                        │    (reuse existing         │                       │
  │                        │     ProxyService)          │                       │
  │                        │                            │                       │
  │                        │ 3. GetSecret(path=         │                       │
  │                        │    "{tenant}/api_keys/     │                       │
  │                        │    {provider}")            │                       │
  │                        │───────gRPC────────────────▸│                       │
  │                        │                            │                       │
  │                        │                            │ 4. check ContextToken │
  │                        │                            │    has_tool_access()  │
  │                        │                            │    + tenant_access()  │
  │                        │                            │                       │
  │                        │                            │ 5. AuditTrail.record  │
  │                        │                            │    (egress.secret_    │
  │                        │                            │     fetch)            │
  │                        │                            │                       │
  │                        │◂───────secret.value────────│                       │
  │                        │                            │                       │
  │                        │ 6. store key in ephemeral  │                       │
  │                        │    AES-256 session RAM     │                       │
  │                        │                            │                       │
  │                        │ 7. HTTP POST with API key  │                       │
  │                        │────────────────────────────┼──────────────────────▸│
  │                        │                            │                       │
  │                        │◂───────────────────────────┼──────HTTP response────│
  │                        │                            │                       │
  │                        │ 8. wipe key from RAM       │                       │
  │                        │    (destroy_session +      │                       │
  │                        │     gc.collect)            │                       │
  │                        │                            │                       │
  │                        │ 9. deanonymize response    │                       │
  │                        │    (if was anonymized)     │                       │
  │                        │                            │                       │
  │                        │ 10. AuditTrail via Shield  │                       │
  │                        │     (if meta.audit)        │                       │
  │                        │────────gRPC RecordAudit───▸│                       │
  │                        │                            │                       │
  │◂──────gRPC response────│                            │                       │
  │                        │                            │                       │
```

## changes in ContextZero

### 1. New graph node: `forward_to_external_api`

Located in `graph.py`. This node replaces or sits alongside the existing `forward_node` depending on the `egress_mode` state flag.

**State extension** — add new fields to `ZeroState`:

```python
class ZeroState(TypedDict):
    # ... existing fields ...

    # Egress-specific fields
    egress_mode: bool                       # True = external API call, False = LLM forward
    egress_tool_name: str                   # e.g. "send_telegram"
    egress_provider: str                    # e.g. "telegram", "slack", "twilio"
    egress_url: str                         # Full endpoint URL
    egress_method: str                      # HTTP method (POST, GET, etc.)
    egress_headers: dict[str, str]          # Additional headers (no auth — injected by node)
    egress_body: dict[str, Any]             # Request body (may be anonymized)
    egress_response: dict[str, Any]         # Raw response from external API
    egress_status_code: int                 # HTTP status code
    audit_enabled: bool                     # Log to Shield AuditTrail
    anonymize_enabled: bool                 # Run PII anonymization pipeline
```

**New node implementation:**

```python
async def fetch_secret_node(state: ZeroState) -> dict[str, Any]:
    """Fetch API key from ContextShield via gRPC GetSecret.

    Secret path convention: {tenant_id}/api_keys/{provider}
    e.g. "acme/api_keys/telegram"

    The secret is stored in the ephemeral AES-256 session —
    it never touches disk and is wiped after use.
    """
    if state.get("error"):
        return {}

    from contextunity.router.cortex.graphs.compiler.platform_tools._base import (
        resolve_tenant_from_state,
    )

    tenant_id = resolve_tenant_from_state(state, binding="zero_fetch_secret")
    provider = state["egress_provider"]
    secret_path = f"{tenant_id}/api_keys/{provider}"

    try:
        from contextunity.core.sdk.clients.shield import ShieldClient

        shield = ShieldClient()
        secret = await shield.get_secret(
            path=secret_path,
            tenant_id=tenant_id,
        )

        if not secret or not secret.get("value"):
            return {"error": f"Secret not found: {secret_path}"}

        # Store in ephemeral AES-256 session (reuse ProxyService sessions)
        service = _ensure_service()
        session = service._get_or_create_session(state["session_id"])
        encrypted_key = session.store.encrypt(secret["value"])

        return {"_encrypted_api_key": encrypted_key}

    except Exception as e:
        logger.error("Failed to fetch secret from Shield: %s", e)
        return {"error": f"Shield secret fetch failed: {e}"}


async def execute_http_node(state: ZeroState) -> dict[str, Any]:
    """Execute HTTP request to external API.

    - Decrypts API key from ephemeral session
    - Injects key into Authorization header
    - Executes request via httpx (async, with timeout)
    - Returns response body and status code
    """
    if state.get("error"):
        return {}

    # Decrypt API key from session
    service = _ensure_service()
    session = service._get_or_create_session(state["session_id"])
    api_key = session.store.decrypt(state["_encrypted_api_key"])

    url = state["egress_url"]
    method = state.get("egress_method", "POST").upper()
    headers = {
        **(state.get("egress_headers") or {}),
        "Authorization": f"Bearer {api_key}",
    }
    body = state.get("egress_body") or {}

    try:
        import httpx

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.request(
                method=method,
                url=url,
                json=body,
                headers=headers,
            )

        return {
            "egress_response": response.json() if response.headers.get("content-type", "").startswith("application/json") else {"text": response.text},
            "egress_status_code": response.status_code,
        }

    except Exception as e:
        logger.error("External API call failed: %s", e)
        return {"error": f"HTTP request failed: {e}"}

    finally:
        # Wipe API key from local scope immediately
        api_key = None  # noqa: F841
        del api_key


async def wipe_secret_node(state: ZeroState) -> dict[str, Any]:
    """Destroy the ephemeral session containing the API key.

    After this node, the API key cannot be recovered from
    ContextZero's process memory.
    """
    service = _ensure_service()
    service.destroy_session(state["session_id"])

    # Force garbage collection to wipe any lingering references
    import gc
    gc.collect()

    logger.info(
        "Egress secret wiped: session=%s provider=%s",
        state["session_id"],
        state.get("egress_provider", "unknown"),
    )
    return {}
```

### 2. Extended graph: `build_egress_graph()`

Extends the existing privacy graph with the egress-specific nodes. The existing `build_zero_graph()` remains unchanged — the egress graph is a new, separate graph.

```python
def build_egress_graph() -> StateGraph:
    """Build the ContextZero egress proxy graph.

    Graph flow:
        session_init → [anonymize_payload] → fetch_secret →
        execute_http → wipe_secret → [deanonymize_response] →
        audit → session_cleanup → END

    Anonymize/deanonymize steps are conditional on state.anonymize_enabled.
    """
    workflow = StateGraph(ZeroState)

    workflow.add_node("session_init", session_init_node)           # existing
    workflow.add_node("anonymize_payload", anonymize_node)         # existing (reused)
    workflow.add_node("fetch_secret", fetch_secret_node)           # NEW
    workflow.add_node("execute_http", execute_http_node)           # NEW
    workflow.add_node("wipe_secret", wipe_secret_node)             # NEW
    workflow.add_node("deanonymize_response", deanonymize_node)    # existing (reused)
    workflow.add_node("audit", audit_node)                         # existing
    workflow.add_node("session_cleanup", session_cleanup_node)     # existing

    workflow.set_entry_point("session_init")

    # Conditional anonymization
    workflow.add_conditional_edges(
        "session_init",
        lambda s: "anonymize" if s.get("anonymize_enabled") else "fetch_secret",
        {"anonymize": "anonymize_payload", "fetch_secret": "fetch_secret"},
    )

    workflow.add_edge("anonymize_payload", "fetch_secret")
    workflow.add_edge("fetch_secret", "execute_http")
    workflow.add_edge("execute_http", "wipe_secret")

    # Conditional deanonymization
    workflow.add_conditional_edges(
        "wipe_secret",
        lambda s: "deanonymize" if s.get("anonymize_enabled") else "audit",
        {"deanonymize": "deanonymize_response", "audit": "audit"},
    )

    workflow.add_edge("deanonymize_response", "audit")
    workflow.add_edge("audit", "session_cleanup")
    workflow.add_edge("session_cleanup", END)

    return workflow
```

### 3. New gRPC RPC: `Egress`

Added to `zero.proto` and implemented in `ZeroServicer`:

```protobuf
// zero.proto — add to ZeroService:
// Egress — Execute an external API call through the zero-trust proxy
// Request payload: {
//   tool_name: string,
//   provider: string,
//   url: string,
//   method?: string (default POST),
//   headers?: {string: string},
//   body?: {arbitrary JSON},
//   anonymize_enabled?: bool,
//   audit_enabled?: bool,
//   tenant_id?: string,
//   session_id?: string,
// }
// Response payload: {
//   status_code: int,
//   response: {arbitrary JSON},
//   anonymized: bool,
//   latency_ms: float,
// }
rpc Egress(contextcore.ContextUnit) returns (contextcore.ContextUnit);
```

**Servicer implementation** in `service/__init__.py`:

```python
async def Egress(self, request, context):
    """Execute external API call through zero-trust egress pipeline."""
    req_unit = None
    try:
        req_unit = self._parse_unit(request)
        data = req_unit.payload or {}

        provider = data.get("provider", "")
        url = data.get("url", "")
        if not provider or not url:
            context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
            return self._build_error("Missing 'provider' or 'url'", "zero:egress:error", req_unit)

        graph = compile_egress_graph()
        state = {
            "session_id": data.get("session_id", f"egress-{uuid.uuid4().hex[:12]}"),
            "tenant_id": data.get("tenant_id", "default"),
            "raw_prompt": "",
            "egress_mode": True,
            "egress_tool_name": data.get("tool_name", ""),
            "egress_provider": provider,
            "egress_url": url,
            "egress_method": data.get("method", "POST"),
            "egress_headers": data.get("headers", {}),
            "egress_body": data.get("body", {}),
            "anonymize_enabled": data.get("anonymize_enabled", False),
            "audit_enabled": data.get("audit_enabled", True),
        }

        result = await graph.ainvoke(state)

        return self._build_response(
            {
                "status_code": result.get("egress_status_code", 0),
                "response": result.get("egress_response", {}),
                "anonymized": result.get("anonymize_enabled", False),
                "latency_ms": result.get("latency_ms", 0.0),
                "error": result.get("error", ""),
            },
            "zero:egress",
            req_unit,
        )

    except Exception as e:
        logger.error("Egress failed: %s", e, exc_info=True)
        context.set_code(grpc.StatusCode.INTERNAL)
        return self._build_error("Internal egress processing error", "zero:egress:error", req_unit)
```

## changes in ContextShield

### 1. New audit event types

Add to `AuditEventType` enum in `audit.py`:

```python
class AuditEventType(str, Enum):
    # ... existing types ...

    # Egress proxy events
    EGRESS_SECRET_FETCH = "egress.secret_fetch"
    EGRESS_API_CALL = "egress.api_call"
    EGRESS_API_ERROR = "egress.api_error"
    EGRESS_SECRET_DENIED = "egress.secret_denied"
```

### 2. New audit helper on `AuditTrail`

```python
def log_egress_event(
    self,
    *,
    event_type: AuditEventType,
    tool_name: str = "",
    provider: str = "",
    target_url: str = "",
    status_code: int = 0,
    latency_ms: float = 0.0,
    request_id: str = "",
    actor: str = "",
    tenant: str = "",
    anonymized: bool = False,
) -> None:
    """Log an egress proxy event."""
    self.record(
        AuditEvent(
            event_type=event_type,
            request_id=request_id,
            actor=actor,
            tenant=tenant,
            severity="info" if event_type == AuditEventType.EGRESS_API_CALL else "warning",
            duration_ms=latency_ms,
            details={
                "tool_name": tool_name,
                "provider": provider,
                "target_url": target_url,
                "status_code": status_code,
                "anonymized": anonymized,
                "summary": f"{tool_name} → {provider} ({status_code})",
            },
        )
    )
```

### 3. Permission mapping update

Add to `interceptors.py` (Zero doesn't call a new Shield RPC — it uses existing `GetSecret` and `RecordAudit`). No Shield-side changes needed for permissions. The existing `shield:secrets:read` and `shield:audit:write` scopes are sufficient.

ContextZero's ContextToken must include:
```python
permissions = [
    "shield:secrets:read",   # fetch API keys from vault
    "shield:audit:write",    # write egress audit events
]
```

This is set during Zero's bootstrap when it requests a session token from Shield.

## changes in ContextRouter

### 1. ContextUnit metadata flags

When Router's Dispatcher graph decides to call an external API tool, it sets metadata flags in the `ContextUnit` before forwarding to Zero:

```python
# In tool_factory.py or the egress tool wrapper:
unit = ContextUnit(
    payload={
        "tool_name": "send_telegram",
        "provider": "telegram",
        "url": "https://api.telegram.org/bot{token}/sendMessage",
        "method": "POST",
        "body": {"chat_id": chat_id, "text": message},
        "anonymize_enabled": True,    # strip PII before external call
        "audit_enabled": True,        # log to Shield AuditTrail
    },
    provenance=["router:dispatcher", "router:egress"],
)
```

### 2. New tool type in `tool_factory.py`: `egress`

```python
def _create_egress_tool(
    name: str,
    description: str,
    config: dict[str, Any],
) -> list[BaseTool]:
    """Create an egress tool that delegates to ContextZero.

    Router never handles API keys. The tool:
    1. Builds a ContextUnit with egress metadata
    2. Sends it to ContextZero via gRPC Egress RPC
    3. Returns the response to the graph

    Config keys:
        provider: External service name (telegram, slack, etc.)
        url: API endpoint URL (may contain {token} placeholder — resolved by Zero)
        method: HTTP method (default POST)
        anonymize_enabled: bool (default False)
        audit_enabled: bool (default True)
        tenant_id: Tenant for secret resolution
    """
    provider = config.get("provider", "")
    url = config.get("url", "")
    anonymize = config.get("anonymize_enabled", False)
    audit = config.get("audit_enabled", True)
    tenant_id = config.get("tenant_id", config.get("project_id", ""))

    def egress_executor(**kwargs: Any) -> dict[str, Any]:
        from contextunity.core.sdk.clients.zero import ZeroClient

        client = ZeroClient()
        result = client.egress(
            tool_name=name,
            provider=provider,
            url=url,
            method=config.get("method", "POST"),
            body=kwargs,
            anonymize_enabled=anonymize,
            audit_enabled=audit,
            tenant_id=tenant_id,
        )
        return result

    from langchain_core.tools import StructuredTool

    tool = StructuredTool.from_function(
        func=egress_executor,
        name=name,
        description=description or f"Egress tool: {name} via {provider}",
    )
    return [tool]
```

Add to `create_tool_from_config()`:
```python
elif tool_type == "egress":
    return _create_egress_tool(name, description, config)
```

### 3. Tool registration via manifest

Projects declare egress tools in `contextunity.project.yaml`:

```yaml
tools:
  - name: send_telegram
    type: egress
    description: "Send a Telegram message"
    config:
      provider: telegram
      url: "https://api.telegram.org/sendMessage"
      method: POST
      anonymize_enabled: true
      audit_enabled: true

  - name: send_slack
    type: egress
    description: "Send a Slack message"
    config:
      provider: slack
      url: "https://slack.com/api/chat.postMessage"
      method: POST
      audit_enabled: true
```

The API key is stored in Shield's vault at `{tenant}/api_keys/telegram`, `{tenant}/api_keys/slack`, etc. — managed via `mise run mint-shield` or the `PutSecret` RPC.

## security checklist

| # | Concern | Mitigation | Verification |
|---|---------|-----------|--------------|
| 1 | API key in Router memory | Router never receives API keys. The `egress` tool type sends only tool name + args to Zero via gRPC. | Grep Router codebase for `api_key`, `Authorization`, `Bearer` — zero hits in tool_factory path |
| 2 | API key in Zero memory after use | `wipe_secret_node` calls `destroy_session()` → `EphemeralAES256Backend.destroy_all_keys()` → `gc.collect()` | Unit test: assert `session._keys` dict is empty after wipe_secret_node |
| 3 | API key in logs | Shield uses `safe_log_value()` for all secret values. Zero never logs the decrypted key. | Audit: zero instances of secret values in structured logs |
| 4 | API key in transit | gRPC TLS between Zero↔Shield (enforced by `grpc_tls_enabled: true` in Ansible). Key in GetSecret response is encrypted at transport layer. | Verify TLS cert pinning in gRPC channel options |
| 5 | Unauthorized secret access | Shield's `ShieldPermissionInterceptor` checks `shield:secrets:read` on the ContextToken before returning any secret | Integration test: token without `shield:secrets:read` → PERMISSION_DENIED |
| 6 | Tenant isolation | `_validate_tenant_access()` in Shield verifies `token.can_access_tenant(tenant_id)`. Secret paths are prefixed with `{tenant_id}/` | Unit test: tenant A cannot fetch tenant B's secrets |
| 7 | PII in external API calls | Anonymization pipeline runs before `fetch_secret` if `anonymize_enabled=true`. PostMaskScanner verifies no PII leaked. | End-to-end test: send prompt with PII → verify external API receives only anonymized tokens |
| 8 | Audit completeness | Both `egress.secret_fetch` and `egress.api_call` events are logged. Even on error, the audit node runs. | Verify JSON-lines audit log contains entries for all test calls |

## dependencies

ContextZero needs `httpx` for async HTTP calls:

```toml
# cu/zero/pyproject.toml — add to [project.dependencies]
"httpx>=0.27.0",
```

## implementation milestones

1. ⬜ Add `egress_*` fields to `ZeroState` in `graph.py`
2. ⬜ Implement `fetch_secret_node` (gRPC client to Shield `GetSecret`)
3. ⬜ Implement `execute_http_node` (httpx async client)
4. ⬜ Implement `wipe_secret_node` (session + key destruction + gc)
5. ⬜ Build `build_egress_graph()` with conditional anonymize/deanonymize edges
6. ⬜ Add `Egress` RPC to `zero.proto` and regenerate stubs
7. ⬜ Implement `Egress` method in `ZeroServicer`
8. ⬜ Add `EGRESS_*` event types to `AuditEventType` in Shield
9. ⬜ Add `log_egress_event` helper to `AuditTrail`
10. ⬜ Add `egress` tool type to Router's `tool_factory.py`
11. ⬜ Create `ZeroClient.egress()` in `contextcore.sdk.clients.zero`
12. ⬜ Update Zero's service ContextToken to include `shield:secrets:read`
13. ⬜ Unit tests: secret wipe verification, tenant isolation, permission checks
14. ⬜ Integration test: Router → Zero → Shield → external API (mocked httpx)
15. ⬜ Update `contextzero-fulldoc.md` with egress proxy documentation

## done criteria

- Router can register an `egress`-type tool via manifest and dispatch external API calls without ever holding an API key
- Zero fetches API keys from Shield, executes the HTTP call, and wipes the key — verifiable via empty `_keys` dict post-call
- Shield records `egress.secret_fetch` and `egress.api_call` audit events in JSON-lines format
- Existing privacy pipeline (`build_zero_graph()`) is unchanged and all 108 tests continue to pass
- PII anonymization works correctly in egress mode when `anonymize_enabled=true`
- All new nodes have unit tests; end-to-end test covers the full Router→Zero→Shield→API flow
