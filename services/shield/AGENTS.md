# ContextShield — Agent Instructions

Security layer: AI Firewall, Policy Engine, PKI & token signing, compliance auditing, gRPC service, and secret management.

## Entry & Execution
- **Workspace**: `services/shield/`
- **Run**: `uv run python -m contextunity.shield`
- **Tests**: `uv run --package contextunity-shield pytest`
- **Lint**: `uv run ruff check .`

## Strict Boundaries & Security Invariants
1. **Secure by Default**: Default deny, fail-closed. No opt-out. Policy evaluation failures must result in immediate `PERMISSION_DENIED`.
2. **Token-Centric Execution**: All authorization decisions are derived solely from the signature and fields of `ContextToken`. Payloads must never declare user identity fields.
3. **KMS Cryptographic Isolation**: Private signing keys MUST be encrypted at rest using a hardware security module (HSM), Cloud KMS, or a local Fernet backend keyed by `SHIELD_MASTER_KEY`.
4. **Secret Management Boundaries**: Shield acts as the vault manager. API keys, DB credentials, and external tokens are stored encrypted and only retrieved by authorized services via token validation.
5. **Jailbreak and PII Detection**: Shield intercepts prompts to scan for prompt injections, jailbreaks, and PII. Shield detects and flags PII, while Router handles PII masking.
6. **Sub-millisecond Performance**: All prompt regex filters and signature evaluations MUST complete in under 1ms to prevent blocking the LLM gateway pipeline.
7. **Project ID Format**: Project IDs must follow the pattern `[a-z0-9][a-z0-9_-]{0,62}`. Delimiters (like colons) are strictly forbidden to prevent token spoofing.
