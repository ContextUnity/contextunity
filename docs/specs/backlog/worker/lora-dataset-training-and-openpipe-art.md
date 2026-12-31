---
id: BKL-WORKER-003
title: "Governed LoRA dataset synthesis, Worker training workflow, and OpenPipe ART trainer candidate"
doc_type: backlog
status: planned
services:
  - worker
  - router
  - brain
  - shield
  - forge
kind: deferred
priority: medium
problem: "Automated model distillation (dataset synthesis from governed traces/engrams, isolated LoRA training, golden-holdout TestMan verification, and tenant-isolated Router shadow deployment) is high complexity and requires mature TestMan, governance, restore proof, and encrypted offload first."
trigger: "Promote after 1.0 once TestMan golden governance, ContextSnapshot restore proof, and sufficient high-signal production traces exist to justify LoRA fine-tuning."
depends_on:
  - W-101
  - W-201
  - S-202
  - F-201
  - B-201
  - B-202
  - B-301
owners:
  - services/worker/
  - services/router/
---

# Governed LoRA dataset synthesis, Worker training workflow, and OpenPipe ART trainer candidate

## 1. Governed LoRA training workflow (formerly Phase 10 CP-10B)

- **Dataset synthesis**: extract PII-scrubbed, governance-eligible `(input, target, verdict)` pairs from Brain traces/engrams; encrypt dataset manifests/blobs via ADR-0015 (`S-101`).
- **Isolated training (`WorkerStrongman`)**: offline Worker-owned `TrainerBackend` SPI supporting tiny CPU fixture parity (`PATH L`) and GPU training (`PATH T`).
- **Evaluation & shadow activation**: mandatory `WorkerTestMan` evaluation against pinned golden holdouts (`W-201`), followed by tenant-isolated LoRA shadow deployment and instant rollback in Router.

## 2. Router Shadow Deployment, Fallback, and Tenant Isolation (formerly Phase 10 CP-10B / CU-314)

- **Tenant-isolated adapter resolution**: resolve trained adapter payloads through a permanent direct ADR-0015 ref (or optional CAS binding) with signed manifest/receipt verification; Router never trains, owns no long-lived decryption keys, and never mutates an active adapter in place.
- **Shadow comparison & fallback**: run tenant-isolated shadow inference through `WorkerTestMan` (`W-201`) against approved baselines; fail closed / fall back to baseline immediately on any policy, lineage, receipt, or fidelity regression.

## 3. Candidate `TrainerBackend`: OpenPipe ART

- Evaluate **OpenPipe ART** as a concrete governed `TrainerBackend` adapter implementing the Worker training SPI without leaking training framework types into Core/Router contracts.
