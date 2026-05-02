# Git History Review & Interaction Culture

**Initiative**: Infrastructure & Operations (`_infra`)
**Priority**: Mid  
**Status**: 📋 Planning  

## 1. Context & Goal
The ContextUnity `main` branch has accumulated unstructured history (the "broken windows" effect). Commits often bundle unrelated changes, lack semantic meaning, or are collapsed into monolithic squashes. Given the strict architectural boundaries of ContextUnity (`ContextRouter`, `ContextBrain`, `ContextCore`), a messy Git history makes tracing bugs across gRPC boundaries and reverting failed platform updates unnecessarily risky.

**Rationale & Impact (MANDATORY)**: WHY are we doing this?
- **Impact**: This drastically reduces cognitive load when investigating systemic bugs (`git bisect` becomes actually useful). Reverts become safe, surgical operations rather than "pray it doesn't break dependencies" gambles.
- **Rationale**: Setting automated tooling (`commitlint`) and teaching AI Agents a strict checklist eliminates human/agent error, forcing compliance with architecture over speed. This pays off immediately in technical debt reduction.

## 2. Boundaries & Invariants
- Modifies `.pre-commit-config.yaml` affecting all developers.
- Modifies `AGENTS.md` to enforce behavior on LLMs.
- Introduces new `.agents/skills/git_hygiene/SKILL.md` that must align with the global rule of "NEVER COMMIT WITHOUT APPROVAL".

## 3. The New Culture: Core Principles
### 1. Enforce Semantic Commits (Conventional Commits)
Every commit must declare its intent and domain.
**Format**: `<type>(<scope>): <description>`

### 2. Atomic Commits
One commit = one logical change. Do not bundle a CI path fix with a domain logic update.

### 3. Boundary Traceability
Changes to `packages/core` (ContextUnit protocols, gRPC schemas) must NEVER be in the same commit as a downstream refactoring in `services/router` or `projects/`. This guarantees that platform evolution is isolated from consumer adaptation.

## 4. Execution Steps (Embedded ToDo)
- [ ] **Phase 1: Pre-commit Enforcement**
  - *Action*: Add `commitlint` (or equivalent) to `.pre-commit-config.yaml`. Provide a basic config allowing standard semantic types (`feat`, `fix`, `docs`, `chore`, `ci`).
  - *Rationale*: Automated gating prevents any poorly named commits from entering the local git graph, completely shutting down the "I'll just squash it later" antipattern.
- [ ] **Phase 2: Agent Protocol Updates**
  - *Action*: Update `AGENTS.md` and create `.agents/skills/git_hygiene/SKILL.md`.
  - *Rationale*: AI Agents write a significant portion of ContextUnity code. If they natively understand atomic grouping (e.g., separating doc updates from core patches), the PR review process accelerates massively.
- [ ] **Phase 3: Repository Settings & Audit**
  - *Action*: Ensure repository rules enforce linear history. Instruct the user to audit the last 50 commits for retrospective learning.
  - *Rationale*: Ensures the server rejects anything that bypassed local hooks.

## 5. User Review Required
> [!IMPORTANT]
> Summarize any high-risk changes or boundary crossings here.
> Please review this plan, particularly the scope of `.pre-commit-config.yaml` changes. Shall we enforce strict conventional commits locally right now?
