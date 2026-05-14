# Zero-Trust Egress Proxy

**Initiative**: `services/router/` — `cortex/privacy/egress/`
**Priority**: High
**Status**: 📋 Planning
**Origin**: Migrated from `docs/plans/zero/high_zero_trust_egress_proxy.md` during zero → router absorption.

## 1. Context & Goal

Enterprise egress control for external API calls via Router privacy module + ContextShield.

**What**: Transform the Router privacy layer from PII-only masking into a universal zero-trust egress gateway. In Enterprise mode, all outbound HTTP calls to external APIs (Telegram, Slack, Twilio, etc.) flow through `cortex/privacy/egress/`, which:

1. Optionally anonymizes PII in the request payload.
2. Fetches a short-lived API key from ContextShield's vault (permission-checked, audit-logged).
3. Executes the HTTP request to the external service.
4. Wipes the API key from RAM immediately after use.
5. Optionally deanonymizes the response before returning to the graph.

**No API keys ever enter the LLM execution path.** Router emits a tool-call shell with `anonymize_enabled` and `audit_enabled` metadata flags, then the privacy egress pipeline handles execution.

**Rationale**: After zero absorption, all privacy logic lives in-process within Router. The egress proxy extends this to cover outbound HTTP calls, ensuring API keys never persist in graph state and PII never leaves the tenant boundary.

### Architecture (post-absorption)

```
┌──────────────────────────────────────────────────────────────────────┐
│  ContextRouter                                                       │
│                                                                      │
│  Dispatcher Graph                                                    │
│  ┌──────────┐    ┌──────────────┐    ┌────────────────────────┐    │
│  │ LLM Node │ →  │ Tool Decision│ →  │ emit Tool Shell         │    │
│  │ (decides │    │ (select tool)│    │ {tool: "send_telegram", │    │
│  │  action) │    │              │    │  args: {chat_id, text}, │    │
│  └──────────┘    └──────────────┘    │  meta: {anonymize: true,│    │
│                                      │         audit: true}}   │    │
│                                      └───────────┬─────────────┘    │
│                                                   │                  │
│                                                   ▼                  │
│  cortex/privacy/egress/ (in-process)                                │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │ anonymize_payload → fetch_secret → execute_http →            │   │
│  │ wipe_secret → deanonymize_response → audit                   │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                  │                                                    │
│                  │ gRPC: Shield.GetSecret (permission-checked)       │
│                  │ gRPC: Shield.RecordAudit (audit trail)            │
│                  ▼                                                    │
└──────────────────────────────────────────────────────────────────────┘
                   │
                   ▼
┌──────────────────────────────────────────────────────────────────────┐
│  ContextShield (Security Authority)                                  │
│  ┌───────────────┐  ┌──────────────┐  ┌────────────────────────┐   │
│  │ Permission     │  │ SecretsHandler│  │ AuditTrail             │   │
│  │ Interceptor    │  │ (GetSecret)  │  │ (RecordAudit)          │   │
│  └───────────────┘  └──────────────┘  └────────────────────────┘   │
│  Secret backends: EnvStore (dev) | VaultStore (prod) | KMSStore    │
└──────────────────────────────────────────────────────────────────────┘
```

### Key difference from original plan

The original plan had Router → gRPC → Zero (separate service) → gRPC → Shield. 
Now it's Router → in-process `cortex/privacy/egress/` → gRPC → Shield. One fewer network hop, no separate container.

## 2. Boundaries & Invariants

### Files to create
- `services/router/src/contextunity/router/cortex/privacy/egress/__init__.py`
- `services/router/src/contextunity/router/cortex/privacy/egress/pipeline.py` — egress node implementations
- `services/router/src/contextunity/router/cortex/privacy/egress/schemas.py` — EgressState, AuditEventType

### Files to modify
- `services/router/src/contextunity/router/cortex/compiler/platform_tools/privacy.py` — add egress tool type
- `packages/core/src/contextunity/core/manifest/router.py` — add egress tool manifest config
- Shield: existing `GetSecret` and `RecordAudit` RPCs suffice. No Shield changes needed.

### Invariants
- Router graph state MUST NOT contain API keys at any point
- API keys fetched from Shield MUST be wiped from RAM after HTTP call (`gc.collect()`)
- Existing privacy pipeline (PII masking) MUST remain unaffected
- ContextToken MUST include `shield:secrets:read` and `shield:audit:write` for egress

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Egress pipeline
- [ ] Create `cortex/privacy/egress/schemas.py` — EgressRequest, EgressResponse, EgressState
- [ ] Implement `fetch_secret_node` — gRPC to Shield `GetSecret`, stores encrypted in ephemeral session
- [ ] Implement `execute_http_node` — httpx async client, injects API key into Authorization header
- [ ] Implement `wipe_secret_node` — destroy session + `gc.collect()`
- [ ] Implement `audit_node` — log `egress.api_call` and `egress.secret_fetch` events to Shield

### Phase 2: Platform tool integration
- [ ] Add `egress` tool type to platform tool registry
- [ ] Register `privacy_egress` platform tool in `platform_tools/privacy.py`
- [ ] Add manifest config for egress tools (provider, url, method, anonymize_enabled, audit_enabled)

### Phase 3: Shield integration
- [ ] Add `AuditEventType.EGRESS_*` event types to Shield
- [ ] Verify ContextToken scope requirements (`shield:secrets:read`, `shield:audit:write`)
- [ ] Verify tenant isolation in secret path resolution (`{tenant}/api_keys/{provider}`)

### Phase 4: Project manifest support
- [ ] Add egress tool type to manifest schema
- [ ] Example manifest config for Telegram/Slack egress tools
- [ ] Documentation

### Phase 5: Testing
- [ ] Unit tests: secret wipe verification, tenant isolation, permission checks
- [ ] Integration test: Router → privacy/egress → Shield (mocked httpx)
- [ ] End-to-end test: send prompt with PII → verify external API receives only anonymized tokens

### Phase 6: Dependencies
- [ ] Add `httpx>=0.27.0` to Router optional dependencies (egress extra)

## 4. User Review Required

> [!IMPORTANT]
> This plan depends on the zero absorption (`high_zero_absorption_into_router.md`) being completed first.
> The `cortex/privacy/` package must exist before egress can extend it.
>
> **Open question**: Should egress be gated behind an Enterprise feature flag, or available in all deployments?
