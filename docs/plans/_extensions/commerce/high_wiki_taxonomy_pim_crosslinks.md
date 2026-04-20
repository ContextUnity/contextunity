# Wiki taxonomy + PIM cross-links (drop Wagtail CMS; Lexical editor; optional wagtailimages + S3)

**Initiative:** ContextCommerce — `extensions/commerce/` (`wiki`, `pim`, `catalogue`)

**Priority:** High

**Status:** Planning

## 1. Context & Goal

- **What:** Keep **Brand**, **TechnologyType**, and **Technology** as canonical Django models in **`contextunity.commerce.wiki`**. **Cross-connect** with **`contextunity.commerce.pim`** where operational workflows need links; **wiki keeps its own pages** via plain Django views/templates (or API) — **not** Wagtail `Page` or snippets. **Remove Wagtail as the CMS** (no page tree, no snippet registry for taxonomy). For **images**, optionally **reuse `wagtailimages.Image`** as the **shared blob store** for both **PIM product imagery** and **wiki surfaces** (logos, inline images), with files **offloaded to S3** via Django storage.

- **Rich text & “nice UI” (chosen stack):** Use **[Lexical](https://lexical.dev/)** as the **editor framework** only (UI: blocks, toolbar, plugins, serialization). The **Lexical** marketing site includes playground demos (e.g. “AI agent editor”) that use **their own** sample stack — **we do not adopt that**. **All** generative/edit assist actions must go through **ContextUnity router tools** exposed per **project manifest** (`contextunity.project.yaml`): the same **tool contracts** the rest of the platform uses, not a separate LLM backend inside commerce or Lexical. Persist editor state as **serialized JSON** (e.g. `JSONField`); serve editing via a **small React** bundle on staff/wiki edit routes — **no** Wagtail `Page` editor or StreamField required.

- **Rationale & impact (mandatory):** Splitting **content navigation** (wiki’s own routes) from **Wagtail’s page/snippet model** avoids CMS lock-in for taxonomy. **`wagtailimages` remains attractive** because it gives a **single `Image` model**, admin pickers, focal points, and **rendition generation** — if product and wiki both `ForeignKey` to `wagtailimages.Image`, you avoid inventing two asset pipelines. Pointing storage at **S3** (via `django-storages` and Django **`STORAGES`**) matches production hosting and large catalogs. **Lexical** is UI-only for rich text; **AI-assisted** actions are **optional product features** implemented as **Lexical commands/plugins** that call **router** endpoints wrapping **manifest-declared tools** (same governance and discoverability as the rest of ContextUnity), **not** Lexical’s demo backends or ad hoc models in commerce. Tradeoff on media: minimal Wagtail (`wagtailcore` + `wagtailimages`; often `wagtailadmin` for the image library) only if that strategy wins; **editor** concerns stay in **Lexical + Django**; **tooling** stays **router + manifest**.

- **Non-goals:** Dropping Oscar; full shopfront redesign; replacing PIM’s role — only clarify boundaries, links, media strategy, and editor stack.

## 2. Boundaries & Invariants

- **Canonical taxonomy location:** **`wiki`** models remain the source of truth for Brand / TechnologyType / Technology bound to the catalogue (avoid duplicating rows).

- **PIM ↔ wiki:** Explicit **cross-links** (FK direction documented in AGENTS.md).

- **Wagtail CMS removal:** No **Wagtail `Page` subclasses** for wiki “sites,” no **`register_snippet`** for brand/tech — those become plain Django.

- **Lexical (editor):**
  - **Persistence:** Store **Lexical editor state** (JSON) in the model — typically **`JSONField`** on wiki article / tech description / PIM long-text entities; version/migrate format explicitly when Lexical schema nodes change.
  - **Rendering:** Read path resolves JSON → HTML (or blocks) for public templates via a **defined serializer** (same stack as edit, or server-side pass where needed).
  - **AI affordances:** Toolbar buttons / Lexical commands invoke **ContextUnity router** only — implementations call **tools registered via the project manifest** (`contextunity.project.yaml`), not built-in Lexical playground backends, not bespoke commerce LLM servers. Django may expose a **thin authenticated proxy** to the router (session, secrets) if the browser cannot call the router directly; **behavior** is still “router tool” semantics. Commerce ships **integration hooks** (how the editor triggers calls, payload shape); **which** tools exist and what they do is **manifest + router** owned.

- **Media (two acceptable patterns):**
  - **Recommended if you want renditions + one library:** Keep **`wagtailimages.Image`**; configure **`STORAGES`** (or Wagtail’s storage hooks, per Wagtail version) so **default/rendition files go to S3**. PIM product images and wiki brand logos both FK (or M2M) to **`wagtailimages.Image`** where appropriate.
  - **Alternative:** Strip Wagtail entirely — **`ImageField` + S3** (or a tiny commerce `MediaAsset` model) and handle thumbnails yourself; no `wagtailimages`.

- **Contracts:** Code that assumed **snippets/pages** changes; code that referenced **`Image`** may stay if you keep `wagtailimages`. Editor consumers use **Lexical JSON contract** for fields that adopt it.

- **Where work lives:** **`extensions/commerce/`** (Lexical UI + proxy glue). **Tool definitions and routing** live in **project manifest + router**; per-deploy projects wire **which** manifest tools the wiki editor may call.

- **Documentation:** Single master plan here until `done/`.

## 3. Execution steps (embedded ToDo)

- [ ] **Phase 1: Inventory** — Map Wagtail usage: pages, snippets, `Image` FKs, admin. Decide **media strategy** (wagtailimages+S3 vs plain `ImageField`+S3). Identify which models get **Lexical-backed** bodies vs plain `CharField`/short text. *Why:* scopes deletion vs retention and editor scope.

- [ ] **Phase 2: Plain Django models in `wiki`** — Replace snippet/Page taxonomy with **`models.Model`**; add wiki routes for listing/detail. Add **`JSONField`** (or equivalent) for Lexical payloads where long-form content applies. *Why:* wiki data model without Wagtail CMS.

- [ ] **Phase 3: Lexical editing shell** — Add a **frontend package** (e.g. Vite/webpack) bundling **Lexical** + required **@lexical/react** plugins: toolbar, lists/links, Notion-like blocks as needed; embed on **staff/wiki edit** routes. Implement **save/load** to and from `JSONField`. Follow [Lexical docs](https://lexical.dev/docs/intro) for editor state only — **do not** embed Lexical playground **AI** stacks (WASM/sample APIs). *Why:* replaces Wagtail editor UX without `Page` models.

- [ ] **Phase 4: Lexical → manifest router tools** — Add **custom Lexical commands** / toolbar actions whose **sole** backend path invokes **ContextUnity router** using **tools declared in `contextunity.project.yaml`** (expand, summarize, extract — whatever the project exposes). Implement **thin Django view or BFF** if the browser must not hold router credentials. **No** parallel AI service in commerce. Feature-flag per tool if needed. *Why:* one governance model — same tools as agents and MCP, not Lexical’s demo backend.

- [ ] **Phase 5: S3 + images** — Configure **django-storages** and **`STORAGES`** so uploads/renditions go to **S3**. If retaining **`wagtailimages`**, wire shared **`Image`** FKs; migrate existing binaries. Integrate **image pick** into Lexical (custom node or inline embed) or side-by-side with Wagtail chooser if slim Wagtail kept. *Why:* one media pipeline.

- [ ] **Phase 6: PIM cross-links** — Implement FKs / bridges between `pim` and `wiki`; PIM long text fields use **Lexical** where Phase 1 scoped them. *Why:* aligned surfaces.

- [ ] **Phase 7: Strip Wagtail CMS** — Remove page/snippet CMS surfaces; keep only **minimal Wagtail** required for **wagtailimages** if strategy A. *Why:* no CMS tree.

- [ ] **Phase 8: Dependents & tests** — Harvester, search, MCP, tasks, pytest; snapshot tests for **Lexical JSON → render** where critical. *Why:* same release train.

- [ ] **Phase 9: Verification & closeout** — Staging: S3 uploads, Lexical save round-trip, AGENTS.md (wiki + Lexical + optional wagtailimages). Move plan to `done/` when merged.

## 4. User review required

> [!IMPORTANT]
> Confirm: (1) **PIM ↔ wiki link shape**, (2) **media strategy** — **A** `wagtailimages` + S3 vs **B** plain files + S3 — and **S3 layout**, (3) **which screens** get Lexical first (wiki-only vs wiki + PIM), and (4) **which manifest router tools** the wiki/PIM editor may call (names/payloads), and whether a **Django→router proxy** is required for auth. AI **must not** rely on Lexical’s playground backends. Adjust before implementation.
