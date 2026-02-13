# contextshield plans

## active

- `high_rust_pyo3_performance_core.md` — Rust/PyO3 rewrite of hot-path (firewall, PII, RAG scanners, Ed25519, audit serialization)

## done

- `core_shield_split.md` — Core/Shield security split with plugin discovery
- `high_pii_masking_gateway.md` — PII masking migrated to contextzero, backward-compat in shield
- `high_rag_security_hardening.md` — RAGContextValidator + chunk filtering in firewall
- `high_rag_chatbot_security_hardening.md` — guard node patterns, context isolation, PII detection
- `high_secrets_encryption_posture.md` — encryption backends (Fernet/KMS), secret patterns
- `high_kms_hsm_signing_rotation.md` — KMS backend + contextctl keygen/rotate
- `high_enterprise_security_controls.md` — KMS/HSM signing, policy engine, delegation chain
- `high_enterprise_compliance_suite.md` — ComplianceChecker (SOC 2, GDPR, HIPAA, PCI DSS)
- `mid_grpc_tls_security.md` — TLS config helpers (create_secure_channel, server credentials)

## notes

- keep shield plans aligned with current router/brain token propagation work.
- masking lives in contextzero; shield re-exports with DeprecationWarning (remove in 0.4.0).
- Rust/PyO3 core is the next major milestone; Python fallback stays for all Rust components.