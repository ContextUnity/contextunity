# Global Hardening Decisions Register

This register records the irreversible security and architectural hardening decisions that bind all phases.

## 1. Token as Single Point of Truth (SPOT)
- **Constraint:** All authentication and authorization MUST flow through the `ContextToken`.
- **Affected:** Shield, Router, Brain, Worker.

## 2. No Autonomous Production Writes
- **Constraint:** AI Agents cannot write to production DBs without explicit CI/human gates.

## 3. Strict Project Boundary
- **Constraint:** Domain logic (`projects/`) MUST NOT leak into the platform (`packages/`, `services/`).

## 4. Universal gRPC Stream Errors
- **Constraint:** All stream errors must be wrapped by the centralized `grpc_error_handler` using `PlatformServiceError`.

## 5. Ed25519 Token Signatures
- **Constraint:** Enterprise deployments must use Ed25519 keypairs via Shield. `HmacBackend` is restricted to open-source or local dev.

## 6. Storage Backend Immutability
- **Constraint:** Object storage paths (S3/R2) must treat objects as immutable. Versioning is handled at the DB layer.

## 7. ContextUnit Provenance
- **Constraint:** Every executed `ContextUnit` must carry an unforgeable cryptographic trace of the originating tenant and workflow.

## 8. Consolidation Cycle Ownership
- **Constraint:** Autonomous background tasks (Consolidation Cycles) must execute under dedicated, scope-restricted service accounts, never user accounts.

## 9. LoRA Pipeline Deferral
- **Constraint:** The Teacher-Student LoRA distillation pipeline is deferred to Phase 10. No shadow implementations are allowed earlier.

## 10. Zero-Trust Egress
- **Constraint:** All outbound network calls by LLMs or agents must route through the ContextNet proxy.

## 11. DB Connection Pooling
- **Constraint:** All PostgreSQL connections must enforce TCP Keepalives and PgBouncer transaction pooling.

## 12. PII Data Masking
- **Constraint:** PII must be masked *before* leaving the ContextShield perimeter.
