---
title: "Documentation authoring and Forge indexing rules"
doc_type: guide
---

# Documentation authoring and Forge indexing rules

Describe the current monorepository in present tense. Verify runtime claims
against live source and tests. Use this file for documentation editing rules;
use [README.md](README.md) to navigate the documentation.

## Authoring and Forge MCP Indexing Standards

To ensure optimal indexing, full-text search, and automated code-graph linkage
by `contextunity-forge-mcp`, all documentation in `docs/` must follow these rules:

### 1. Frontmatter Metadata
Every documentation file must begin with YAML frontmatter specifying `title` and
`doc_type`:

```yaml
---
title: "Document Title"
doc_type: architecture # One of: architecture, adr, api, guide, contract
---
```

- `doc_type` enables precise scoping in `search_docs`.
- Permitted `doc_type` values: `architecture`, `adr`, `api`, `guide`, `contract`. Default is `guide`.

### 2. Sectioning and Headings
- Forge splits markdown files into distinct searchable sections (`doc:<path>:<section_index>`) by headings (`#`, `##`, `###`).
- Each section is independently indexed in SQLite FTS (BM25 ranking).
- Keep sections focused and bounded to single architectural or operational concerns.

### 3. Code Symbol Linkage (`references_doc` / `documents`)
- Reference exact code symbols (functions, classes, methods, modules) in backticks:
  e.g. `RunRecorder`, `release_tool_receipt_reservation`, `contextunity.router.modules`.
- Identifiers must follow standard identifier characters (`[a-zA-Z_][a-zA-Z0-9_.:]*`).
- Inside backticks, name a function or method without call parentheses.
- Forge automatically generates bidirectional graph edges:
  `doc_section -> documents -> code_node` and `code_node -> references_doc -> doc_section`.
- Linked documentation sections are surfaced automatically when inspecting symbols via `code_map_inspect`.

### 4. Architectural Invariants (`is_invariant: true`)
- Non-negotiable architectural rules, security boundaries, and lifecycle contracts must be declared inside blockquote callouts matching:
  - An alert tag (`[!IMPORTANT]`, `[!WARNING]`, or `[!NOTE]`)
  - The exact keyword `Invariant:`

```markdown
> [!IMPORTANT]
> Invariant: Service handlers must validate token scopes before dispatch.
```

- Forge flags these sections with `is_invariant: true`, prioritizing them at the top of symbol inspections and impact analyses.

### 5. Links and References
- Check commands, paths, defaults, and public claims against live source and tests.
- Use repository-relative Markdown links (e.g. `[code-quality](architecture/code-quality.md)`).
- Keep client names, private hosts, credentials, and deployment-specific paths out of public documentation.
- Do not edit `contextunity-llm-context/` by hand.
- Keep task state in the current work record. Mark superseded decisions clearly and link the current decision.

## Verification

- Rebuild the Forge index to verify documentation parsing:
  `contextunity-forge-mcp build .`
- Confirm indexed doc sections, invariants, and edge counts:
  `contextunity-forge-mcp query overview`
- Search and verify specific sections:
  `search_docs` or `get_doc`
- Verify a changed page's commands and paths against current source and tests.
- Check local links and run documentation validation.
- After code and docs settle, run `scripts/collect-llm-context.sh` from the repository root and review the resulting diff.
