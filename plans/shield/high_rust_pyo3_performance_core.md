# Rust/PyO3 Performance Core for ContextShield

> Created: 2026-02-13
> Priority: HIGH
> Status: PLANNED

## Goal

> [!WARNING]
> **ContextShield IS NOT YET in Rust.** Currently, the entire project and all services (including Shield) operate exclusively in Python.
> This plan describes a future theoretical migration (performance core), which has not started and is NOT utilized in production.

Rewrite performance-critical Shield components in Rust with PyO3 bindings.
Python remains the orchestration layer; Rust handles hot-path operations.

## What Moves to Rust

| Component | Current (Python) | Why Rust | Expected Speedup |
|-----------|-----------------|----------|-------------------|
| **Firewall validators** | `validators.py` — regex patterns | Regex is 10-50x faster in Rust (`regex` crate). On high-throughput APIs, <0.01ms per check | 10-50x |
| **PII pattern scanner** | `pii.py` — regex matching | Same regex benefit. Health/finance data scanning is latency-sensitive | 10-50x |
| **RAG poisoning scanner** | `rag.py` — pattern + unicode checks | Unicode analysis + multi-pattern scanning in one pass (Aho-Corasick) | 5-20x |
| **Token signature verification** | `ed25519.py` — via `cryptography` lib | Ed25519 verify is already fast in C, but Rust allows zero-copy + batch verify | 2-5x |
| **Audit event serialization** | `audit.py` — JSON serialization | High-throughput event formatting (serde_json vs json.dumps) | 5-10x |

## What Stays in Python

| Component | Reason |
|-----------|--------|
| `Shield` orchestrator | Orchestration logic, not a hot path |
| `ShieldMiddleware` | Async glue code, not CPU-bound |
| `PolicyEngine` | Rule evaluation is already <0.1ms |
| `DelegationChain` | Signing happens once per request |
| `ComplianceChecker` | Runs on-demand, not per-request |
| `RevocationStore` | Redis I/O bound, not CPU bound |
| `TLSConfig` | Configuration, not runtime |
| `contextctl CLI` | CLI tool, latency irrelevant |
| `KmsBackend` | Network-bound (KMS API calls) |

## Architecture

```
Python (orchestration)              Rust (hot path via PyO3)
─────────────────────               ────────────────────────
Shield.check()                      → _shield_rs.check_injection(text)
  ├── InjectionValidator            → _shield_rs.check_jailbreak(text)
  ├── JailbreakValidator            → _shield_rs.scan_pii(text, patterns)
  ├── PIIValidator                  → _shield_rs.scan_rag_context(text)
  └── RAGContextValidator           → _shield_rs.verify_ed25519(sig, pub)
                                    → _shield_rs.serialize_audit_event(...)
```

### Crate Structure

```
contextshield-rs/
├── Cargo.toml
├── src/
│   ├── lib.rs              # PyO3 module registration
│   ├── validators/
│   │   ├── mod.rs
│   │   ├── injection.rs    # Compiled regex patterns (Aho-Corasick)
│   │   ├── jailbreak.rs    # Jailbreak heuristics
│   │   └── pii.rs          # PII pattern matching
│   ├── rag/
│   │   ├── mod.rs
│   │   └── scanner.rs      # RAG poisoning detection
│   ├── crypto/
│   │   ├── mod.rs
│   │   └── ed25519.rs      # Ed25519 verify (ring/ed25519-dalek)
│   └── audit/
│       ├── mod.rs
│       └── serializer.rs   # Fast JSON event serialization
└── tests/
    └── ...
```

### Build Integration

```toml
# contextshield/pyproject.toml addition
[build-system]
requires = ["maturin>=1.0,<2.0"]
build-backend = "maturin"

[tool.maturin]
module-name = "contextshield._shield_rs"
```

## Python Fallback Pattern

Every Rust-accelerated function has a Python fallback for environments
where the native extension can't be built:

```python
# contextshield/firewall/validators.py
try:
    from contextshield._shield_rs import check_injection as _check_injection_rs
    _USE_RUST = True
except ImportError:
    _USE_RUST = False

class InjectionValidator:
    def check(self, text: str) -> ValidatorResult:
        if _USE_RUST:
            # Rust hot path — returns (passed, severity, reason, pattern)
            passed, sev, reason, pattern = _check_injection_rs(text)
            return ValidatorResult(
                validator=self.name, passed=passed,
                severity=Severity(sev), reason=reason,
                matched_pattern=pattern,
            )
        # Python fallback (current implementation)
        return self._check_python(text)
```

## Implementation Steps

### Phase 1 — Scaffold and Firewall (Week 1)

1. Create `contextshield-rs/` crate with Cargo.toml + PyO3 setup
2. Port injection patterns to Rust (Aho-Corasick for multi-pattern)
3. Port jailbreak patterns
4. Add Python bindings + fallback
5. Benchmark: Python vs Rust validators

### Phase 2 — PII + RAG Scanners (Week 2)

1. Port PII patterns to Rust
2. Port RAG poisoning scanner
3. Single-pass multi-pattern scanning (all validators in one Rust call)
4. Benchmark

### Phase 3 — Crypto + Audit (Week 3)

1. Ed25519 batch verification via `ring` or `ed25519-dalek`
2. Audit event serialization via `serde_json`
3. Benchmark

### Phase 4 — Build + Distribution (Week 4)

1. Maturin build integration
2. Pre-built wheels for Linux x86_64 + aarch64
3. CI pipeline (GitHub Actions with Rust + Python matrix)
4. Documentation

## Dependencies (Rust)

| Crate | Purpose |
|-------|---------|
| `pyo3` | Python bindings |
| `regex` | Fast regex engine |
| `aho-corasick` | Multi-pattern matching in one pass |
| `ring` or `ed25519-dalek` | Ed25519 operations |
| `serde` + `serde_json` | Fast JSON serialization |
| `unicode-normalization` | Unicode control char detection |

## Success Criteria

- [ ] Rust validators pass the same test suite as Python versions
- [ ] Benchmark shows ≥10x improvement for pattern matching
- [ ] Python fallback works transparently when Rust extension unavailable
- [ ] Pre-built wheels available for major platforms
- [ ] No new runtime dependencies for Python-only users

## Risks

| Risk | Mitigation |
|------|------------|
| Build complexity for users | Pre-built wheels + Python fallback |
| Maintenance burden (two implementations) | Rust is canonical; Python is minimal fallback |
| PyO3 version compatibility | Pin PyO3 version, test on Python 3.11-3.13 |
| Cross-platform builds | GitHub Actions + maturin-action for CI |

## Related Plans

- `core_shield_split.md` (DONE) — current Python implementation
- `high_rag_security_hardening.md` (DONE) — RAG scanner to port
