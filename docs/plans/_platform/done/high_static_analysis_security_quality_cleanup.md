# Static Analysis Security & Quality Cleanup

**Initiative**: Platform-wide static-analysis hardening across Commerce, Router, and RAG UI
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal

A pi-lens broad code review reported several recurring issue families across the monorepo. Most raw findings are noisy because the scan includes vendor/minified/generated files, but five categories represent real platform risk or maintainability debt:

1. SQL injection warnings in Commerce harvester/matcher code.
2. Path traversal warnings in Commerce file/config/image/import paths.
3. Bare `except:` usage in Commerce.
4. Duplicate code in Router and Commerce.
5. High complexity in the RAG UI.

**Rationale & Impact:**

- SQL/path findings affect security boundaries around imported supplier data, matcher queries, image handling, and local file operations. Even when current call sites are trusted, these paths are high-risk because Commerce processes externally supplied feeds and operator-provided config.
- Bare `except:` hides operational failures and can swallow `KeyboardInterrupt`/`SystemExit`, causing unsafe background command behavior and impossible debugging.
- Router/Commerce duplication increases bug-fix drift in service execution, LLM/provider wrappers, matcher templates, and PIM JavaScript/template logic.
- RAG UI complexity increases regression risk in auth/session/chat state, makes reviews slow, and creates hidden coupling between composables, stores, and server middleware.

The goal is not to blindly fix every scanner line. The goal is to create a curated, test-driven cleanup track that separates true positives from false positives, fixes security-critical issues first, and leaves vendor/generated noise out of quality gates.

## 2. Boundaries & Invariants

### In Scope

- `extensions/commerce/src/contextunity/commerce/harvester/**`
- `extensions/commerce/src/contextunity/commerce/mcp/tools/matching/**`
- `extensions/commerce/src/contextunity/commerce/core/images.py`
- `extensions/commerce/src/contextunity/commerce/core/management/commands/**`
- `extensions/commerce/src/contextunity/commerce/pim/templates/**` and first-party PIM JavaScript only.
- `services/router/src/contextunity/router/**` duplicate-code hotspots reported by jscpd.
- `extensions/rag/ui/**` first-party UI composables, stores, server middleware, and export utilities.
- Static-analysis configuration/excludes for pi-lens/ruff/jscpd where supported.

### Out of Scope / Must Exclude From Gates

- Vendored/minified JavaScript:
  - `**/vendor/**`
  - `**/*.min.js`
  - `extensions/commerce/src/contextunity/commerce/pim/static/pim/js/vendor/**`
- Generated Astro/types output:
  - `docs/website/.astro/**`
- Migrations unless the finding is exploitable at runtime.
- Broad rewrites of Commerce/RAG product features unrelated to the flagged issue families.

### Invariants

- Do not change database schema unless a specific SQL/path finding requires it and a migration plan is approved separately.
- Do not break existing harvester config formats without compatibility tests.
- Do not move vendor files into source lint gates; exclude them instead.
- Do not replace Django/Oscar admin conventions with generic abstractions that reduce framework clarity.
- Keep Router platform boundaries intact: no Commerce-specific logic in `contextunity.router` or `contextunity.core`.
- Any security validation failure must raise a typed `ContextUnityError` subclass where platform code is involved; Django form/admin validation may use Django-native validation errors.

## 3. Execution Steps (Embedded ToDo)

### Phase 0 — Scope & Baseline the Scanner Output

- [ ] Export a filtered pi-lens report that excludes vendor/generated paths. This prevents chasing minified code and makes the remaining finding count meaningful.
  - Suggested exclude set: `**/vendor/**`, `**/*.min.js`, `docs/website/.astro/**`, `**/migrations/**`, `node_modules/**`.
- [ ] Create a triage spreadsheet/table in this plan or a sibling appendix with columns: `finding`, `file`, `line`, `true_positive`, `risk`, `fix_strategy`, `test_required`.
- [ ] Run targeted grep/AST checks for each issue family to confirm exact current locations before editing:
  ```bash
  rg -n "execute\(|raw\(|cursor\.execute|format\(|f\".*SELECT|\.extra\(" extensions/commerce/src/contextunity/commerce
  rg -n "open\(|Path\(|resolve\(|joinpath\(|FileSystemStorage|default_storage" extensions/commerce/src/contextunity/commerce
  rg -n "except:\s*$" extensions/commerce
  ```

### Phase 1 — Commerce SQL Injection Hardening

- [ ] Inspect all SQL warning locations in Commerce harvester/matcher and classify them:
  - parameterized query already safe;
  - dynamic table/column identifier risk;
  - raw string interpolation risk;
  - migration/test-only false positive.
- [ ] For value parameters, convert to DB-driver parameter binding rather than string interpolation.
  - Psycopg style: `cursor.execute("... WHERE id = %s", [value])`.
  - Django ORM preferred where practical.
- [ ] For dynamic identifiers, add an explicit allowlist/identifier quoting helper local to Commerce persistence/query modules. Do not place Commerce schema logic in Core.
- [ ] Add regression tests for malicious values such as `"x'; DROP TABLE ...; --"` and suspicious identifiers such as `"foo;DELETE"`.
- [ ] Verify matcher query behavior still returns expected rows for normal filters and rejects/escapes unsafe identifiers.

### Phase 2 — Commerce Path Traversal Hardening

- [ ] Inventory all Commerce path traversal warnings and categorize by operation:
  - operator config path;
  - supplier-uploaded/imported file;
  - image download/cache path;
  - Django storage path;
  - management-command local-only path.
- [ ] Introduce a Commerce-local path validation helper for file-system paths that must stay within a base directory:
  ```python
  def resolve_under_base(base: Path, candidate: str | Path) -> Path:
      resolved_base = base.resolve()
      resolved_candidate = (resolved_base / candidate).resolve()
      if not resolved_candidate.is_relative_to(resolved_base):
          raise ValidationError("Path escapes allowed base directory")
      return resolved_candidate
  ```
- [ ] For Django storage object names, validate logical storage keys separately from filesystem paths. Reject absolute paths, `..`, NUL bytes, and backslash traversal.
- [ ] Add tests for `../`, absolute paths, URL-encoded traversal where applicable, and valid nested paths.
- [ ] Ensure image/fetcher code logs sanitized path labels, not full sensitive local paths.

### Phase 3 — Commerce Bare Except Cleanup

- [ ] Replace `except:` with typed exceptions or `except Exception as exc` only when immediately wrapping/logging with context.
- [ ] Preserve `KeyboardInterrupt` and `SystemExit` behavior in management commands and scripts.
- [ ] Where failures are expected fallback behavior, log the exception with bounded/sanitized context and add unit tests for fallback paths.
- [ ] Add a targeted static check or ruff rule if feasible so new bare excepts fail CI for Commerce source.

### Phase 4 — Duplicate Code Reduction in Router and Commerce

- [ ] Filter jscpd output to first-party, non-vendor files and rank duplicates by risk and churn.
- [ ] Router candidates to inspect first:
  - LLM provider wrappers with duplicated request/response/error handling.
  - `node_executors/federated.py` and `node_executors/platform.py` duplicated execution/error paths.
  - SQL planner/verifier/visualizer shared config patterns.
- [ ] Commerce candidates to inspect first:
  - PIM matcher template script partials.
  - Product/stock/dealer modal JavaScript fragments.
  - Harvester DB persistence helpers.
- [ ] Extract only stable, repeated behavior into named helpers/components. Do not create generic `utils` dumping grounds.
- [ ] Add regression tests or snapshot/template tests where extraction touches rendered UI or execution behavior.

### Phase 5 — RAG UI Complexity Reduction

- [ ] Exclude generated/build output and run a RAG-UI-focused complexity report only on first-party files.
- [ ] Prioritize these hotspots from the report:
  - `extensions/rag/ui/composables/useAgui.ts`
  - `extensions/rag/ui/composables/useHttpClient.ts`
  - `extensions/rag/ui/utils/export/pdf.ts`
  - `extensions/rag/ui/utils/export/markdown.ts`
  - `extensions/rag/ui/utils/bookmark.ts`
  - auth middleware/API handlers with high boolean/parameter complexity.
- [ ] Split large composables by responsibility:
  - transport/client state;
  - chat session state;
  - streaming/event handling;
  - persistence/bookmarks;
  - export formatting.
- [ ] Replace long parameter lists with typed options objects where call sites remain readable.
- [ ] Convert deeply nested branches to guard clauses and named predicates.
- [ ] Add or update UI/unit tests around auth/session state, export output, and bookmark behavior before/after refactors.

### Phase 6 — Quality Gate Configuration

- [ ] Update pi-lens/static-analysis excludes so vendor/generated files do not dominate reports.
- [ ] Add targeted CI/static checks for the actionable issue families where practical:
  - no bare `except:` in Commerce source;
  - no raw SQL interpolation in Commerce query modules except allowlisted identifier helpers;
  - no unsafe path joining in Commerce storage/import modules.
- [ ] Document the accepted false-positive policy for migrations, vendor files, and generated files.

### Phase 7 — Verification

- [ ] Run Commerce targeted tests after SQL/path/except fixes:
  ```bash
  cd extensions/commerce
  uv run pytest tests -q
  ```
- [ ] Run Router targeted tests after duplicate-code extraction:
  ```bash
  uv run pytest services/router/tests -q
  ```
- [ ] Run RAG UI checks after complexity refactors from `extensions/rag/ui` using the package's configured commands.
- [ ] Run static checks again with filtered scope and attach before/after counts to this plan.
- [ ] Run MemPalace hygiene after any file moves/deletes:
  ```bash
  python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py
  ```

## 4. User Review Required

> [!IMPORTANT]
> This plan touches Commerce security-sensitive data import/query paths, Router shared execution abstractions, and RAG UI architecture. It must be executed in phases with tests and review after each phase. Do not attempt a single mega-refactor. Approval is required before implementing any code changes from this plan.

## 5. Acceptance Criteria

- Filtered static-analysis report excludes vendor/generated noise and shows actionable counts only.
- All true-positive Commerce SQL injection findings are fixed or documented with evidence as false positives.
- Commerce path traversal sinks validate base-directory or storage-key constraints.
- Commerce has no bare `except:` in first-party source except explicitly documented generated/legacy exclusions.
- Router/Commerce duplicate cleanup reduces repeated execution/template logic without introducing generic helper sprawl.
- RAG UI highest-complexity files are split or simplified with behavior-preserving tests.
- Targeted tests and static checks are green for each touched component.
