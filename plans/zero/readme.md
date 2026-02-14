# contextzero plans

## active

- `permission_scopes_shield_integration.md` — remaining: permission enforcement, Shield integration, audit traces, voice (future)

## done

- `done/high_privacy_proxy_persona_engine.md` — core privacy proxy (anonymize/deanonymize, persona, gRPC, LangGraph, Router tools, 108 tests)
- `done/mid_echo_framework_capabilities.md`

## notes

- Zero uses ContextUnit envelope for all gRPC calls, same as Brain and Shield
- Dual-mode tools use CONTEXTZERO_GRPC_HOST env var for auto-discovery
- `Permissions.ZERO_ANONYMIZE` exists in Core; deanonymize/check_pii/audit pending
- 78 service contract tests validate ProxyService, AuditTrail, export consistency