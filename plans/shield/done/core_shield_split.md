# Plan: Core (Public) / Shield (Pro) Security Split

> Created: 2026-02-13
> Priority: HIGH
> Status: DONE (2026-02-13)

## Goal

Split security into two tiers:
- **contextcore** (public GitHub): Protocol/interfaces + unsigned dev mode
- **contextshield** (private repo): Ed25519, KMS, delegation chains, revocation, policy engine

## Complexity Assessment

### What stays in contextcore (PUBLIC)

| Component | Effort | Notes |
|-----------|--------|-------|
| `ContextToken` dataclass | 0 (as-is) | No changes needed |
| `TokenBuilder` (mint, attenuate, verify) | 0 (as-is) | Already works |
| `SigningBackend` Protocol | SMALL (simplify) | Keep interface only |
| `SignedPayload` dataclass | 0 (as-is) | Wire format stays |
| `token_utils` (serialize/parse/extract) | SMALL (refactor) | Remove HMAC fallback, add optional shield import |
| `SharedSecurityConfig` | SMALL (simplify) | Remove HMAC fields, add `signing_backend_class` |
| Security disabled by default | SMALL | `enabled=False` default |

### What moves to contextshield (PRO)

| Component | Effort | Notes |
|-----------|--------|-------|
| `HmacBackend` → REMOVE | 0 | Delete entirely |
| `Ed25519Backend` → implement | MEDIUM (~100 LOC) | `cryptography` library |
| `KmsBackend` → implement | MEDIUM (~80 LOC) | Google Cloud KMS SDK |
| `DelegationChain` → NEW | MEDIUM (~150 LOC) | Multi-block attenuation |
| `PolicyEngine` → NEW | MEDIUM (~120 LOC) | Rule-based authorization |
| `RevocationStore` → NEW | SMALL (~60 LOC) | Redis-backed revocation |
| `contextctl` CLI → NEW | MEDIUM (~200 LOC) | Key gen, token mint |
| Auto-discovery of backend | SMALL (~30 LOC) | Plugin system |

### Total effort

| Tier | Estimated LOC | Days |
|------|---------------|------|
| contextcore cleanup | ~50 changes | 0.5 |
| Ed25519Backend | ~100 new | 0.5 |
| KmsBackend | ~80 new | 0.5 |
| DelegationChain | ~150 new | 1 |
| PolicyEngine | ~120 new | 1 |
| RevocationStore | ~60 new | 0.5 |
| contextctl CLI | ~200 new | 1 |
| Tests | ~300 new | 1 |
| **TOTAL** | **~1060** | **~6 days** |

## Architecture: Plugin Discovery

contextcore discovers shield backends at runtime via entry points:

```python
# contextcore/signing.py — stays in core
def get_signing_backend(config: SharedSecurityConfig) -> SigningBackend | None:
    """Get signing backend. Returns None if security disabled."""
    if not config.enabled:
        return None
    
    # Try importing from contextshield (Pro)
    try:
        from contextshield.signing import create_backend
        return create_backend(config)
    except ImportError:
        import logging
        logging.getLogger(__name__).info(
            "contextshield not installed — running in unsigned mode. "
            "Install contextshield for Ed25519/KMS signing."
        )
        return None
```

## File Layout After Split

```
contextcore/ (PUBLIC)
├── tokens.py         # ContextToken, TokenBuilder (unchanged)
├── signing.py        # SigningBackend Protocol + SignedPayload + get_signing_backend()
├── token_utils.py    # serialize/parse (backend=None → unsigned)
├── config.py         # SharedSecurityConfig (simplified)
└── __init__.py       # exports

contextshield/ (PRIVATE/PRO)
├── signing/
│   ├── __init__.py
│   ├── ed25519.py    # Ed25519Backend
│   ├── kms.py        # KmsBackend (Google Cloud KMS)
│   └── factory.py    # create_backend() entry point
├── authorization/
│   ├── __init__.py
│   ├── chain.py      # DelegationChain (multi-block attenuation)
│   ├── policy.py     # PolicyEngine (rule-based)
│   └── revocation.py # RevocationStore (Redis)
├── masking/          # (already exists — PII)
├── firewall/         # (already exists — AI firewall)
└── cli/
    └── contextctl.py # Key generation, token minting
```

## Migration Steps

### Phase 1: Core cleanup (day 1)
1. Remove HmacBackend from contextcore/signing.py
2. Keep only: SigningBackend Protocol + SignedPayload + get_signing_backend()
3. Update token_utils: backend=None → unsigned mode (no signature)
4. Set security.enabled=False by default
5. Update __init__.py exports
6. Fix tests

### Phase 2: Shield Ed25519 (day 2)
1. Implement Ed25519Backend in contextshield/signing/ed25519.py
2. Implement factory in contextshield/signing/factory.py
3. Add `contextctl keygen` command
4. Integration tests

### Phase 3: Shield KMS (day 3)
1. Implement KmsBackend in contextshield/signing/kms.py
2. Add `contextctl kms-setup` command
3. Integration tests with mock KMS

### Phase 4: Advanced features (days 4-6)
1. DelegationChain (multi-block attenuation)
2. PolicyEngine (rule-based authorization)
3. RevocationStore (Redis-backed)
4. contextctl CLI (full)
5. Documentation
