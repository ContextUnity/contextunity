---
name: Documentation Standard
description: How to shape, normalize, and maintain ContextUnity documentation artifacts across humans and AI agents.
---

# Documentation Standard

## Goal
Continuously shape, normalize, and maintain all ContextUnity documentation artifacts (Astro docs, READMEs, plans, AGENTS.md, skills) into a coherent, discoverable, and version-aligned system.

## Core Responsibilities

### 1. Structure Enforcement
Every ContextUnity service follows this canonical layout:
```text
services/<service>/
  README.md         # Human-friendly quickstart (< 1 min read)
  AGENTS.md         # AI-operational contract & topology constraints
  src/              # Code
  tests/            # Tests
```
*Service-level `*-fulldoc.md` and legacy `CONTRIBUTING.md` files are strictly DEPRECATED. Their content must be distributed to the Astro site (`website/`), `README.md`, and `AGENTS.md`.*

### 2. Information Hierarchy & Audience Layering
- **Global/Human**: `website/src/content/docs/` (Astro site — guides, API reference, architecture)
- **Service/Human**: `services/<service>/README.md` (quickstart, what/why/how-to-run)
- **AI Agents**: `services/<service>/AGENTS.md` (local context), `.agents/skills/` and `.agents/workflows/` (execution playbooks)
- **Operations**: standalone `../planner/plans/` (roadmaps, active tasks)

### 3. Canonical Document Models

**README.md** — answers in under 1 minute:
- What is this service?
- How to install/run it locally?
- Core configuration (env vars table)
- Links to full Astro documentation & AGENTS.md

**AGENTS.md** — laconic, exact, actionable:
- **Role**: One-line purpose
- **Entry & Execution**: How to run, test (`uv run pytest`), lint (`uv run ruff check .`)
- **Code Standards**: Link to `.agent/skills/code_standards/SKILL.md` (400-line limit, Pydantic, Ruff)
- **Boundaries**: Hard rules (e.g., "Use ContextUnit", "No direct DB access")
- **Golden Paths**: Step-by-step workflows (adding tables, adding gRPC methods, etc.)
- **Config Table**: Essential env vars with descriptions

### 4. Drift Detection & Validation
- **Source-First (HARD RULE)**: NEVER write directory trees, CLI commands, import paths, or module references from memory or from legacy docs. Always verify against real source with `find`/`ls`/`grep` first. Legacy fulldocs are frequently stale.
- **Fact-Checking (Non-Negotiable)**: Never document planned features as reality. Verify via `grep`/`list_dir` before asserting existence.
- **CLI Flags**: Check actual CLI code (`cli.py`, `__main__.py`) for real flag names — fulldocs often have outdated flags (e.g., `--permissions` vs `--set`, `--services`).
- **Public Sandbox Safety**: Do NOT leak client-specific implementations (CONTEXTMED, Pink Pony, etc.) into public docs.
- **Broken Links**: Detect references to deleted files (e.g., `rules/code-standards.md`, `*-fulldoc.md`).
- **Stale Paths**: Fix outdated source paths (e.g., `src/cu/brain/` → `src/contextunity/brain/`).
- **Phantom Directories**: Watch for directories that exist in fulldoc but were never implemented or were moved to a different service (e.g., `subagents/` documented in Worker but actually lives in Router).

### 5. Code-to-Docs Roadmap Synchronization
When checking off a plan from standalone `../planner/plans/`:
- Update `website/src/content/docs/core/roadmap.md`
- Update the target Astro component page
- Verify no client names or hallucinated features leaked

### 6. Execution Workflow

**Step 0 — Verify Source (MANDATORY FIRST STEP)**:
Before writing or rewriting any documentation, deeply inspect the codebase for actual implementation architecture. Audit the real structure to avoid hallucinations:
```bash
# Get real directory tree
find services/<svc>/src/ -type f -name '*.py' ! -path '*__pycache__*' | sort

# Get real CLI commands
grep -n '@app.command\|def.*command' services/<svc>/src/**/cli.py

# Get real mise tasks
cat services/<svc>/.mise.toml
```
Compare the output against existing docs. Document ONLY what exists.

**Step 1 — Discover & Verify**: Scan for `*-fulldoc.md` blobs, stale references,
and unsynced plans. Use `mempalace-workflow` only when prior rationale may
matter, and verify recalled claims against the current authority.
- **MemPalace Hygiene**: After documentation stabilizes, run
  `python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py --apply`
  once and pass its output to the active `mempalace_sync` MCP tool. The script
  only generates arguments; never start a competing daemon writer. Store only
  durable knowledge that passes the checkpoint admission gate.

**Step 2 — Normalize**:
- Deep technical content → Astro site pages (`website/src/content/docs/<service>/`)
- AI constraints and golden paths → `AGENTS.md`
- Quickstart and config → `README.md`
- Delete the legacy file

**Step 3 — Link**: README links to AGENTS.md and Astro site. AGENTS.md links to code standards skill.

**Step 4 — Validate**:
- README readable in < 1 minute?
- AGENTS.md strictly directive?
- All directory trees match real `find` output?
- All CLI commands match real `cli.py` / `.mise.toml`?
- All import paths match real source files?
- No broken links to deleted rules/ or fulldoc files?
