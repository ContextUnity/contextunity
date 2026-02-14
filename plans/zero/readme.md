# contextzero plans

## active

- `high_privacy_proxy_persona_engine.md` — Privacy proxy pipeline (95% complete — remaining: deanonymize scope, voice)

## done

- `done/mid_echo_framework_capabilities.md`

## completed milestones

- gRPC service (ZeroServicer, 6 RPCs, zero.proto) — DONE
- LangGraph privacy pipeline (8-node graph) — DONE
- Router tools (5 tools, dual-mode: local + RPC) — DONE
- Registered as Router builtin graph (privacy_proxy) — DONE
- Masking layer shared with Shield — DONE
- fulldoc documentation — DONE
- 108 tests passing — DONE
- `Permissions.ZERO_ANONYMIZE` in Core — DONE

## remaining

- `zero:deanonymize` permission in Core (only `zero:anonymize` exists)
- ContextUnit.security scopes enforcement for anonymize/deanonymize ops
- Shield policy integration (mask before external calls)
- Voice morphing (future — not started)

## notes

- Zero uses ContextUnit envelope for all gRPC calls, same as Brain and Shield
- Dual-mode tools use CONTEXTZERO_GRPC_HOST env var for auto-discovery
- 78 service contract tests validate ProxyService, AuditTrail, export consistency