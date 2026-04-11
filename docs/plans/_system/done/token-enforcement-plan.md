# Token Enforcement & Unified Auth — Plan

> [!WARNING]
> **DEPRECATED (2026-04-01)**: The concepts of `EnforcementMode`, `SECURITY_ENFORCEMENT=off|warn`, and `UnsignedBackend` described in this plan were entirely **removed** by the subsequent [Asymmetric Security Isolation](security_asymmetric_isolation.plan.md) architecture. Security is now **always enforced** natively.
> This document remains only as a historical artifact of when token validation was first introduced.

**Date:** 2026-02-17 (updated: 2026-02-19)
**Status:** ✅ Code complete — only deploy activation remaining
**Complexity:** Critical
**Blast Radius:** High (ALL services)

---

## Context

ContextUnity token enforcement is broken:
- Interceptors exist but **don't actually validate** permissions (just log + pass through)
- Some services have interceptors, some don't
- Some clients send tokens, most don't
- contextunity.core already has `TokenValidationInterceptor` and `TokenMetadataInterceptor` — nobody uses them
- Zero was returning "0 entities masked" because the interceptor silently passed unauthenticated requests

## Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Deploying enforcement breaks production | High | Critical | `warn/enforce` toggle, gradual rollout |
| Not all client-side calls found | Medium | High | grep audit + integration tests |
| Token serialization format changes | Low | Critical | Tests, backward compat in deserialize |
| Performance overhead from interceptor | Low | Medium | Token deserialization is fast (base64 JSON) |
| Brain deploy blocks all existing clients | High | Critical | Deploy clients FIRST, then enforcement |

