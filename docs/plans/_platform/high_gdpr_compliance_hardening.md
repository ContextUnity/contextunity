# GDPR Compliance Hardening
**Initiative**: `services/zero`, `services/shield`, `packages/core`
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal
- **Goal**: Implement project-specific persistent encryption for PII data masking (replacing ephemeral AES-256 session keys) to ensure GDPR compliance with stable, non-ephemeral keys.
- **Rationale & Impact**: Currently, `contextunity.zero` utilizes ephemeral RAM-only AES-256 keys that rotate out, making long-term PII storage impossible. By transitioning to a non-ephemeral, project-specific key architecture:
  1. Projects can securely use `contextunity.zero` to encrypt PII when writing data to their own databases.
  2. The encrypted payload can be reliably decrypted later during read operations or LLM calls.
  3. ContextZero will seamlessly use this project key instead of an ephemeral one when communicating with LLMs on behalf of a specific project.

## 2. Boundaries & Invariants
- **Shield (Enterprise Mode)**: Shield must manage and distribute the persistent PII keys to projects at startup or via RPC.
- **Router (Open Source Mode)**: Router must store and manage the PII encryption keys identically to how it handles LLM Model Keys (e.g., Local config or Redis).
- **Core Abstraction**: The `EncryptionBackend` in Zero (`masking/encryption.py`) must be refactored to support dynamically injecting contextual project keys.
- **Zero Trust Model**: The raw keys must NEVER leak out of Zero or Shield; they remain secure enclaves.

## 3. Execution Steps (Embedded ToDo)
- [ ] **Phase 1: Define Secret/Key Model**
  - Implement the loading and retrieval of the project's PII key originating either from `ContextShield` (Enterprise) or `ContextRouter` (Open source).
- [ ] **Phase 2: Refactor Zero Encryption Backends** (`services/zero/src/contextunity/zero/masking/encryption.py`)
  - Create a new `ContextualProjectKeyBackend` that implements key retrieval logic from the secure context, falling back to existing behavior when not present or in dev mode.
- [ ] **Phase 3: Refactor Zero Mapping Store** (`services/zero/src/contextunity/zero/masking/store.py`)
  - Restructure `MappingStore` to utilize the contextual project key for long-term consistency vs. the strict ephemeral `DestroySession` constraint.
- [ ] **Phase 4: Integrate LLM Call Interception** (`services/zero/src/contextunity/zero/proxy.py`)
  - Ensure the Zero service automatically utilizes the persistent project key when unmasking PII payloads returned by the LLM.
- [ ] **Phase 5: Update Tests & Documentation**
  - Add integration tests proving the capability to encrypt on day 1 and decrypt on day 2. Update `AGENTS.md` and Astro docs.
- [ ] **Phase 6: Key Rotation Strategy & Re-encryption Worker**
  - The platform will encrypt data using sub-keys generated from the main `CU_PII_ENCRYPTION_KEY`.
  - Implement a `contextunity.worker` (Huey/Temporal) triggered automatically by a **key rotation** event or a **revocation** event. The worker asynchronously re-encrypts all existing DB records using the newly generated key.

## 4. User Review Required
> [!IMPORTANT]
> **Open Questions for Architecture Approval**
> 1. **Key Rotation Strategy**: *[RESOLVED]* The platform scales encryption via generated keys based on the explicit project key. Both rotation and revoke actions will trigger the re-encryption worker.
> 2. **DB Re-encryption**: *[RESOLVED]* A background worker task (via `contextunity.worker`) will be automatically triggered immediately upon a key rotation.
> 3. **Key Identity**: *[RESOLVED]* An explicit new parameter `CU_PII_ENCRYPTION_KEY` will be used to enforce separation of concerns.
> 4. **Rotation Configuration**: *[OPEN]* Who is responsible for triggering the rotation? Will Shield Enterprise handle automated scheduling, while OpenSource lacks automated rotation?
> 5. **Key Loss & Recovery Strategy**: *[OPEN]* If the main `CU_PII_ENCRYPTION_KEY` is explicitly changed or lost, should we require an explicit recovery command (e.g., `contextshield project-rotate-pii --old-key <key>`) to execute the database re-encryption?
> 6. **KMS Integration Option**: *[OPEN]* Should we consolidate this functionality to support KMS transparently? We could use the exact same principles planned for Shield (`signing/kms.py` / Vault), linking this PII encryption requirement directly to the broader Shield Secrets/Encryption plan.
