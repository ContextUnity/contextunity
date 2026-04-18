# ContextRouter — Security Hardening

**Initiative**: `services/router/`
**Priority**: Medium
**Status**: 📋 Planning
**Date**: 2026-04-17
**Source**: Security scan verification (2026-04-17)

## 1. Context & Goal

Address security findings in the Router service: SQL validation weakness in the analytics pipeline and the fail-open Shield integration pattern. The Router is the primary user-facing entry point — input validation and security posture directly affect the attack surface.

**Rationale**: While SQL injection risk is contained (read-only replica) and fail-open is intentional for availability, these represent defense-in-depth gaps that should be systematically hardened.

## 2. Boundaries & Invariants

- All changes in `services/router/src/contextunity/router/`
- Must not break 717 existing tests
- SQL validation must not reject legitimate LLM-generated analytical queries
- Fail-open/fail-closed is a _config_ change, not a code removal

## 3. Execution Steps (Embedded ToDo)

### Phase 1: SQL Analytics Hardening
*Low risk (read-only replica) but defense-in-depth needed.*

- [ ] **1.1** Add SQL keyword blocklist to `validate_sql_syntax()` in `platform_tools/sql/helpers.py`:
  - Block: `DROP`, `TRUNCATE`, `ALTER`, `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `GRANT`, `REVOKE`
  - Case-insensitive, word-boundary matching
- [ ] **1.2** Add SQL query length limit (configurable, default 10,000 chars)
- [ ] **1.3** Consider optional `sqlglot` AST validation for structural safety (research feasibility)
- [ ] **1.4** Tests: verify blocklist catches mutations, allows valid SELECT/WITH/CTE queries

### Phase 2: Shield Integration Mode
*Depends on: [Shield Phase 6](../shield/high_service_hardening.md)*

- [ ] **2.1** Add `SHIELD_CHECK_MODE` config option: `fail_open` (default) | `fail_closed`
- [ ] **2.2** In `shield_check.py`: when `fail_closed`, Shield RPC failure → `ShieldCheckResult(blocked=True, reason="Shield unavailable")`
- [ ] **2.3** Add health check: Router startup verifies Shield is reachable when `fail_closed` mode is configured
- [ ] **2.4** Update AGENTS.md with config option documentation
- [ ] **2.5** Tests: fail-open allows on error, fail-closed blocks on error

### Phase 3: Exception Hygiene (Deferred — systematic)
*171 bare `except Exception` blocks across the codebase. Not a single fix.*

- [ ] **3.1** Audit `except Exception` blocks in Router — categorize as intentional resilience vs silent swallowing
- [ ] **3.2** Replace silent swallowing with at minimum `logger.exception()` calls
- [ ] **3.3** For gRPC stream handlers: keep broad catches but ensure `grpc_stream_error_handler` wrapper is used

## 4. User Review Required

> [!IMPORTANT]
> - Phase 1 (SQL) is self-contained and safe to implement standalone
> - Phase 2 depends on Shield having real `VerifyToken` — currently the fail-closed mode would block all requests since `VerifyToken` always returns True anyway
> - Phase 3 is a systematc debt cleanup — scope separately if needed
