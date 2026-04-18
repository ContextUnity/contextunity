# ContextShield Security Mitigation Strategy

> **Status**: IN PROGRESS
> **Updated**: 2026-04-17
> **Note**: **🚧 UNDER DEVELOPMENT 🚧** — contextunity.shield is currently under active development. The mitigation systems described here (dynamic threat response, firewall policies) are architectural blueprints and are **NOT YET** active in the production environment.
> 
> **Production Secret Deployment**: During production deployment, secrets (like `SHIELD_MASTER_KEY` or `CU_PROJECT_SECRET`) will NOT be stored in standard project `.env` files. Following Linux best practices, they will be stored in highly restricted `/etc/contextunity/services/` systemd environment files, readable **ONLY by the root user**. See `plans/infra/high_systemd_env_files.md`. Note that in isolated production environments with pure root access, internal TLS may be optionally omitted if physical network isolation is guaranteed.

**Related**: [Service Hardening Plan](./high_service_hardening.md) — tracks stub RPC implementation (`VerifyToken`, `EvaluatePolicy`, `CheckCompliance`, `MintToken`), input validation hardening, and fail-closed enterprise mode.

## Goal
Oversee foundational platform encryption and deployment cryptography.

## Open Mitigations

- [ ] **M1.1: Secrets Vaulting**: Integrate Ansible Vault for all `.env` / `secrets.yml` files across the infrastructure deployment playbooks. Plaintext secrets must not exist on disk.
- [ ] **M1.3: Advanced KMS Integration**: Implement `KmsTransitBackend` to wrap and unwrap the `SHIELD_MASTER_KEY` using GCP KMS or AWS KMS.
- [ ] **M1.5: Admin Anomaly Detection**: Develop an `AdminAnomalyDetector` within Shield to monitor and rate-limit contextunity.view `SuperAdmin` actions.
- [ ] **M1.6: Master Key Escrow**: Establish a secure protocol for offline backup of the `SHIELD_MASTER_KEY` (e.g. encrypted USB drive or KMS escrow) to prevent permanent loss.

*(Note: M1.2 PgSecretStore is covered under `plans/shield/high_secrets_vault_and_encryption.md`)*

## Federated Project Mitigations
- [ ] **M6.1: Least Privilege DSN**: Ensure projects using federated SQL execution (like CONTEXTMED) provision a strictly **Read-Only** database user for the `DATABASE_URL` stream connection.
- [ ] **M6.2: Transaction Fallback**: Add `SET default_transaction_read_only = TRUE` to the project-side SQL executor session parameters as a defense-in-depth fallback.
