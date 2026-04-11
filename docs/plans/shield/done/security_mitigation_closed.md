# Security Risk Mitigation — Master Plan (Defense in Depth)

> **Created**: 2026-02-19
> **Status**: 🟢 Closed (Archived Plan)
> **Scope**: ContextUnity service mesh + CONTEXTMED project

> [!WARNING]
> This plan has been archived and moved to `done`. All **open (unimplemented)** security mitigations have been extracted to an active overlay plan at: `plans/shield/high_security_mitigation_overlay.md`. This document now serves only as a historical reference of the security layers that were successfully implemented.

---

## Contents

1. [Threat Model](#1-threat-model)
2. [Layer 1 — RAG Poisoning](#2-layer-1--rag-poisoning)
3. [Layer 2 — SQL Validator Bypass](#3-layer-2--sql-validator-bypass)
4. [Layer 3 — God-Mode Token Theft](#4-layer-3--god-mode-token-theft)
5. [Layer 4 — Zero RAM Dump](#5-layer-4--zero-ram-dump)
6. [Layer 5 — Sandbox Escape](#6-layer-5--sandbox-escape)
7. [Layer 6 — Master Key Compromise](#7-layer-6--master-key-compromise)

---

## Threat Model & Implemented Layers

This model tracks how security is enforced across Trust Boundaries and different abstraction levels in the mesh:
- Token-based service mesh auth (`ServicePermissionInterceptor`)
- SecureTool (tool permissions)
- PostgreSQL RLS
- gRPC mTLS
- RAGContextValidator
- Stream authentication

## Implemented Mitigations Summary

- **Layer 1 (Context Poisoning)**: The `RAGContextValidator` module and injection scanners have been implemented to ensure malicious instructions inside documents cannot override system prompts. Future items include guard nodes and UNTRUSTED CONTEXT markings.
- **Layer 2 (SQL Bypass)**: `validate_sql()` has been implemented to parse and reject forbidden SQL functions (DML). Bound execution strictly controls tenant context over the BiDi stream. Future: Recommending Read-Only Users on the project scope.
- **Layer 3 (God-Mode)**: `brain_admin` PostgreSQL BYPASSRLS isolation implemented. Trace tracking on all operations. Future: adding TTL bounds for admin tokens.
- **Layer 4 (RAM Dump of PII)**: Ephemeral AES-256 keys built and actively rotating. Future: eager destruction patterns and container hardening.
- **Layer 5 (Sandbox Escape)**: Execution endpoints are prepared but strictly unimplemented. Future requires rigorous gVisor/firecracker usage.
- **Layer 6 (Master Key)**: Partial. Cryptographic generation of master keys using Fernet established. Future: Secrets Vault phase execution and true KMS integration.

_This is an archived summary. All open actionable mitigations have been ported to individual Active plans across Worker, Shield, View, Zero, and Router._
