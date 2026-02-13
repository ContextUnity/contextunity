# Unified PIM Admin Interface — Implementation Status

> Created: 2026-02-08 | **Updated: 2026-02-09 — Phases 1–3 implemented**

## Strategy

Django Admin (Jazzmin) as PIM Hub, linked to Wagtail (content) and Oscar Dashboard (operations).
Three admins remain, but Django Admin is the primary PIM entry point with cross-links.

## Implementation (completed 2026-02-09)

### Phase 1: PIM Hub ✅

| Item | Status | File |
|------|--------|------|
| **1.1** Sidebar nav links | ✅ | `config/settings.py` — `JAZZMIN_SETTINGS.custom_links`, `usermenu_links`, `topmenu_links` |
| **1.2** Matching dashboard | ✅ | `src/harvester/admin.py` — `DealerProductAdmin.matching_view` + APIs |
| **1.2** Matching template | ✅ | `templates/admin/harvester/matching/index.html` |
| **1.3** Brand/Tech links | ✅ | `src/catalogue/admin.py` — `brand_with_link`, `tech_links`, `dealer_products_link` |

Matching dashboard features:
- Filterable by dealer, brand, status, text search
- Paginated (50/page), stats bar with match rate
- HTMX inline search for Oscar products per row
- Link and Skip APIs with JSON responses
- Keyboard navigation (J/K/F/S)

### Phase 2: AI Copilot Sidebar ✅

| Item | Status | File |
|------|--------|------|
| **2.1** Sidebar template | ✅ | `templates/admin/catalogue/product/change_form.html` |
| **2.2** Panel endpoint | ✅ | `src/api/views/ai_panel.py` — `ProductAIPanelView` |
| **2.2** Chat + SSE | ✅ | `src/api/views/ai_panel.py` — `ProductAIChatView` |
| **2.2** URL registration | ✅ | `src/api/urls.py` |

Quick actions: Enrich All, Improve Description, Generate SEO, Classify Category, Translate, Find Matches.
Chat: free-form text with intent detection (placeholder until ContextRouter Mutator agent).
SSE streaming for action responses with OOB field updates.

### Phase 3: Audit Trail ✅

| Item | Status | File |
|------|--------|------|
| **3** PatchAuditLog model | ✅ | `src/catalogue/models.py` |
| **3** Migration | ✅ | `src/catalogue/migrations/0036_patchauditlog.py` |
| **3** Admin (read-only) | ✅ | `src/catalogue/admin.py` — `PatchAuditLogAdmin` + `PatchAuditLogInline` |

### Styles

- `src/core/static/admin/css/pim_admin.css` — shared PIM admin styles

---

## Remaining / Future Work

- **AI actions**: currently placeholder responses; wire to ContextRouter Gardener/Mutator agents
- **Auto-match**: bulk auto-matching for high-confidence items via Matcher agent
- **PatchAuditLog integration**: record patches from AI actions in `PatchAuditLog`
- **Matching AI suggestions**: pre-computed match candidates from Matcher agent

## Rules

- Don't rewrite Oscar Dashboard or move Oscar models to Wagtail
- Jazzmin + HTMX — no SPA, no GraphQL for admin
- Theme: Jazzmin (AdminLTE 3 + Bootstrap 4)
