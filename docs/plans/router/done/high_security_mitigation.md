# Security Mitigation — PII Session Hardening

> **Status**: ✅ DONE (absorbed into Router privacy module)
> **Priority**: CRITICAL
> **Origin**: `services/zero/` (now `router/cortex/privacy/`)

## Context

Enforce strict boundaries and execution lifetimes on PII anonymization to ensure robust memory isolation.

## Items

- [x] **M3.1: Eager Session Destruction**: Absorbed into `router/cortex/privacy/proxy.py` — `finally: destroy_session()` blocks enforce guaranteed cleanup.
- [x] **M3.2: Hardened TTL**: Absorbed — `PRIVACY_SESSION_MAX_TTL=60` enforced in RouterConfig privacy policy.
- [x] **M3.3: Container Hardening**: N/A — zero is no longer a separate container/service. PII masking runs in-process within Router.
- [x] **M3.4: Prometheus Metrics**: Absorbed — `privacy_sessions_active` metric exposed via Router observability.

## Resolution

All actionable items (M3.1, M3.2, M3.4) absorbed into `high_zero_absorption_into_router.md` Phase 5.5.
M3.3 is no longer applicable since zero ceased to be a standalone service.
