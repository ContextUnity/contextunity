# contextshield plans

## active

- `high_secrets_vault_and_encryption.md` — Secrets Vault (PgStore/Vault) + Encryption Engine (age/KMS Transit) + 6 new gRPC RPCs
- `high_rust_pyo3_performance_core.md` — Rust/PyO3 rewrite of hot-path (firewall, PII, RAG scanners, Ed25519, audit serialization)

## done

- `done/core_shield_split.md` — Core/Shield security split with plugin discovery
- `done/high_enterprise_compliance_suite.md` — ComplianceChecker (SOC 2, GDPR, HIPAA, PCI DSS)
- `done/high_enterprise_security_controls.md` — KMS/HSM signing, policy engine, delegation chain
- `done/high_kms_hsm_signing_rotation.md` — KMS backend + contextctl keygen/rotate
- `done/high_rag_chatbot_security_hardening.md` — guard node patterns, context isolation, PII detection
- `done/high_rag_security_hardening.md` — RAG security hardening
- `done/high_secrets_encryption_posture.md` — encryption backends (Fernet/KMS), secret patterns
- `done/mid_grpc_tls_security.md` — TLS config helpers

## notes

- masking lives in contextzero; shield re-exports with DeprecationWarning (remove in 0.4.0).
- Rust/PyO3 core is the next major milestone; Python fallback stays for all Rust components.
- shield.proto defines 8 RPCs: Scan, EvaluatePolicy, CheckCompliance, RecordAudit, MintToken, VerifyToken, RevokeToken, GetStats
- 180 tests passing (including 47 for delegation, policy, revocation).