# ContextCommerce Implementation Plan (Ordered)

## Overview

Цей документ консолідує всі плани ContextCommerce в порядку впровадження від базової інфраструктури до повноцінної AI-платформи.

## Implementation Phases

### Phase 1: Foundation & Data Model (Weeks 1-4)

**1.1 Site Synchronization Architecture**
- **Plan:** `site-sync-architecture.md`
- **Priority:** HIGH
- **Complexity:** MEDIUM
- **Dependencies:** None
- **Description:** Створення моделі даних для синхронізації з сайтом (raw/staging/normalized/matching layers)
- **Deliverables:**
  - Schema `site_catalog.*` з таблицями
  - XML importer pipeline
  - Match process з 5-level priority
  - Двосторонній export

**1.2 Horoshop API Integration**
- **Plan:** `horoshop-api-sync.md`
- **Priority:** HIGH
- **Complexity:** HIGH
- **Dependencies:** 1.1
- **Description:** Заміна XML на Horoshop API для read/write operations
- **Deliverables:**
  - Horoshop API connector (read operations)
  - Phase 0 importer без schema changes
  - Dual-run parity validation
  - Write-back operations з auditing

**1.3 Vector Knowledge Base + Taxonomy**
- **Plan:** `vector-taxonomy-kb.md`
- **Priority:** HIGH
- **Complexity:** HIGH
- **Dependencies:** 1.1
- **Description:** Створення vector KB для semantic search
- **Deliverables:**
  - Separate Postgres DB з pgvector
  - Knowledge nodes extraction з Harvester DB
  - Taxonomy agent з canonical paths
  - Product embeddings
  - Hybrid search (vector + FTS)
  - Perplexity integration
  - Redis shared memory

### Phase 2: Agent Workflows (Weeks 5-8)

**2.1 Admin Copilot Interface**
- **Plan:** `admin-copilot-interace.md`
- **Priority:** HIGH
- **Complexity:** HIGH
- **Dependencies:** 1.1, 1.2, 1.3
- **Description:** Інтерактивний адміністративний інтерфейс з чатом
- **Deliverables:**
  - Django Admin interface з чатом+формою патчів
  - SSE endpoint для streaming подій від ContextRouter
  - Allowlist полів для безпечних змін
  - Audit trail для кожної операції
  - HTMX+Alpine UI для інтерактивності

**2.2 Agent Workflows for Content Completion**
- **Part of:** `horoshop-api-sync.md` (Workflow A & B)
- **Priority:** MEDIUM
- **Complexity:** HIGH
- **Dependencies:** 1.3, 2.1
- **Description:** Автоматичне наповнення контенту за допомогою агентів
- **Deliverables:**
  - Inventory Scanner agent
  - Site Completeness agent
  - Content Planner agent
  - Research agent (Perplexity)
  - Copywriter agent (LLM)
  - Horoshop Update agent
  - Audit/Trace agent
  - Human-in-the-loop review workflow

### Phase 3: Advanced Features (Weeks 9-12)

**3.1 MCP Apps Integration**
- **Plan:** `mcp-apps-integration.md`
- **Priority:** MEDIUM
- **Complexity:** MEDIUM
- **Dependencies:** 2.1
- **Description:** Інтерактивні міні-інтерфейси в чаті
- **Deliverables:**
  - MCP App Server з tool definitions
  - "tool+UI" contract
  - Two-way communication (iFrame → tools)
  - Security model (tokens, CSP, allowlist)
  - MVP App (product match review або patch approval queue)
  - SSE streaming для tool events
  - Audit trail для всіх operations

**3.2 Canonical Product Model**
- **Part of:** `horoshop-api-sync.md` (Canonical Product Record section)
- **Priority:** MEDIUM
- **Complexity:** MEDIUM
- **Dependencies:** 1.1, 1.2
- **Description:** Канонічна модель товару з provenance
- **Deliverables:**
  - Canonical field set (identity, naming, brand/model, attributes, site linkage)
  - Canonical "text card" для vector KB
  - Integration з Harvester module

### Phase 4: Enterprise Features (Weeks 13-16)

**4.1 Multi-tenant Support**
- **Priority:** HIGH
- **Complexity:** HIGH
- **Dependencies:** All previous phases
- **Description:** Multi-tenant isolation для enterprise deployments
- **Deliverables:**
  - Tenant-scoped queries
  - Row-level security
  - Tenant-aware caching
  - Audit logs per tenant

**4.2 Advanced Analytics**
- **Priority:** LOW
- **Complexity:** MEDIUM
- **Dependencies:** 4.1
- **Description:** Analytics та insights з memory usage patterns
- **Deliverables:**
  - Memory usage analytics
  - User behavior insights
  - Performance optimization
  - Memory quality metrics

## Risk Assessment

### High Risk Items

1. **Horoshop API Integration** (1.2)
   - **Risk:** API changes, rate limits, missing documentation
   - **Mitigation:** Dual-run parity validation, fallback to XML

2. **Vector KB Performance** (1.3)
   - **Risk:** Slow queries, high memory usage
   - **Mitigation:** Benchmarking, incremental rollout, monitoring

3. **Agent Workflows** (2.2)
   - **Risk:** Low-quality content, hallucinations
   - **Mitigation:** Human-in-the-loop review, confidence thresholds

### Medium Risk Items

1. **Admin Copilot UI** (2.1)
   - **Risk:** Complex UI, SSE stability
   - **Mitigation:** HTMX+Alpine for simplicity, robust error handling

2. **MCP Apps** (3.1)
   - **Risk:** Security vulnerabilities, iframe issues
   - **Mitigation:** Strict CSP, token validation, audit trails

## Dependencies Matrix

| Plan | Depends On |
|------|------------|
| 1.1 Site Sync | None |
| 1.2 Horoshop API | 1.1 |
| 1.3 Vector KB | 1.1 |
| 2.1 Admin Copilot | 1.1, 1.2, 1.3 |
| 2.2 Agent Workflows | 1.3, 2.1 |
| 3.1 MCP Apps | 2.1 |
| 3.2 Canonical Model | 1.1, 1.2 |
| 4.1 Multi-tenant | All previous |
| 4.2 Analytics | 4.1 |

## Success Criteria

### Phase 1 (Foundation)
- [ ] Site sync model operational
- [ ] Horoshop API read/write working
- [ ] Vector KB with hybrid search functional

### Phase 2 (Agents)
- [ ] Admin Copilot UI usable
- [ ] Agent workflows producing quality content
- [ ] Human-in-the-loop review effective

### Phase 3 (Advanced)
- [ ] MCP Apps integrated and secure
- [ ] Canonical product model stable

### Phase 4 (Enterprise)
- [ ] Multi-tenant isolation working
- [ ] Analytics providing actionable insights

## Timeline Estimate

- **Phase 1:** 4 weeks
- **Phase 2:** 4 weeks
- **Phase 3:** 4 weeks
- **Phase 4:** 4 weeks

**Total:** 16 weeks (4 months)

## Notes

- Phases can overlap where dependencies allow
- Each phase includes testing and documentation
- Buffer time included for unexpected issues
- Regular reviews after each phase