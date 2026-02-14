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
- `shield_proto_and_router_tools.md` — gRPC proto (8 RPCs), Router security tools (dual-mode), fulldoc

## notes

- keep shield plans aligned with current router/brain token propagation work.
- masking lives in contextzero; shield re-exports with DeprecationWarning (remove in 0.4.0).
- Rust/PyO3 core is the next major milestone; Python fallback stays for all Rust components.
- shield.proto defines 8 RPCs: Scan, EvaluatePolicy, CheckCompliance, RecordAudit, MintToken, VerifyToken, RevokeToken, GetStats
- Router tools provide dual-mode operation: local package + gRPC auto-discovery
- 43 integration tests verify proto stubs, token propagation, policy+token, tool discovery
- 78 service contract tests (test_service_contracts.py) verify API signatures, proto RPCs, roundtrip, exports
- Contract audit found Shield.check() vs .scan() mismatch — verified .check() is canonical
- compile_protos.sh now copies generated stubs to root for backward compat
- `.agent/skills/service_contracts/` skill documents all API contracts