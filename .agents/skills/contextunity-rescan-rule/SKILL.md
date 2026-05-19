---
name: contextunity-rescan-rule
description: "MANDATORY: Enforces the Source Authority Stack and Rescan Rule. Use this skill BEFORE starting any new task, phase, or milestone to prevent context drift and ensure alignment with canonical documentation."
---

# ContextUnity Rescan Rule

## Overview
This skill enforces the `docs/architecture/rescan_rule.md` and `docs/architecture/source_authority.md` protocols. Agents must use this skill to refresh their context and verify the current state of the codebase against the canonical architecture before writing any code.

## 1. The Source Authority Stack
When resolving conflicts between different sources of truth in ContextUnity, prioritize sources in this exact order (highest to lowest):
1. **Canonical Vocabulary & Manifesto** (`docs/naming/canonical_vocabulary.md`, `legacy_to_canonical_bridge.md`)
2. **Phase Documents** (`planner/roadmap/phase-XX/phase-XX.md`)
3. **Active Plans** (`planner/plans/active/`)
4. **gRPC Contracts** (`packages/core/protos/`)
5. **Current Code Implementation** (Only trust as ground truth of *what is*, never *what should be*)

## 2. The Rescan Execution (Checklist)
Whenever starting a new task, you MUST perform these actions:
- [ ] **Read Phase Doc:** Use `view_file` on the current Phase and Milestone docs to understand the boundaries.
- [ ] **Read Canonical Vocab:** Verify terms in `docs/architecture/legacy_to_canonical_bridge.md`. Do not carry forward legacy debt.
- [ ] **Read Active Plan:** Review the specific task or plan markdown file.
- [ ] **Inspect Code:** Use `mcp_lean-ctx_ctx_read` or `mcp_lean-ctx_ctx_search` to verify the actual current state of the files you intend to modify. Do NOT trust your memory.

## 3. The Rescan Trace
After performing the rescan, you MUST log your findings. Add a "Rescan Trace" block to the active task document or the root `progression.md`:

```markdown
### Rescan Trace: [Date/Task]
- [x] Read Phase document
- [x] Verified Canonical Vocabulary
- [x] Inspected code state for: `[files]`
- **Findings:** `[Note any legacy debt or conflicts found]`
```

If you find a conflict between your plan and the canonical docs, state it clearly and ask the user how to proceed based on the Source Authority Stack.
