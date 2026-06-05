# ContextUnity Environment & Tooling Setup

This document outlines the essential tools required to develop, search, and manage the ContextUnity workspace. Installing and configuring these utilities ensures optimal AI assistant performance, token-efficient file operations, and precise structural code manipulation.

---

## Required Tooling Summary

| Tool | Core Purpose | Scope | Primary Execution |
| :--- | :--- | :--- | :--- |
| **`ast-grep`** (`sg`) | Structural, AST-based code search & rewrite | Local CLI | `sg -p "my_pattern"` |
| **`lean-ctx`** | Token-efficient context engineering & caching | MCP Server | Integrated in agent system |
| **`mempalace`** | Persistent vector memory, agent diaries, and ADR search | MCP Server + Local CLI | `mempalace mine <dir>` |
| **`griffe`** | Python API extraction from AST/docstrings | Local CLI | `uv tool install griffe` |

---

## Detailed Installation Guide

### 1. ast-grep (`sg`)
`ast-grep` is a modern, high-performance tool built on Tree-sitter for structural searches (e.g., finding actual call hierarchies, decorator layouts, or enforcing architectural boundaries) instead of regex.

#### Installation
*   **Via Homebrew (Linux/macOS)**:
    ```bash
    brew install ast-grep
    ```
*   **Via Cargo (Rust)**:
    ```bash
    cargo install ast-grep --locked
    ```
*   **Via npm**:
    ```bash
    npm install -g @ast-grep/cli
    ```

#### Typical Usage for Agents
```bash
# Find all occurrences of a function with a specific argument pattern
sg -p "$X.validate_token($Y)"
```

---

### 2. lean-ctx
`lean-ctx` acts as the context engineering layer. It intercepts read operations to compress files, cache unchanged contents (~13 tokens for repeat reads), and structure directory trees.

#### Installation
`lean-ctx` is typically provisioned as an MCP server.
```bash
npm install -g lean-ctx
```
Configure it in your AI assistant's configuration file (e.g., `~/.config/Claude/config.json` or equivalent) as an MCP server.

#### Advanced CLI Usage (Direct Commands)
If the `lean-ctx` CLI is installed and running, you can execute direct session or knowledge commands in the terminal:
*   `lean-ctx overview` — Get summary of current files and compression metrics.
*   `lean-ctx session status` — View the active session ID, token metrics, and tasks.
*   `lean-ctx knowledge recall "query"` — Lookup local facts or architectural designs.
*   `lean-ctx gain` — View overall token savings and optimization statistics.

---

### 3. MemPalace
`mempalace` is a local-first semantic memory system that stores agent diaries, architectural documentation, and historical context verbatim without losing detail.

#### Installation
Install via `pip` or `pipx`:
```bash
pip install mempalace
# or using pipx
pipx install mempalace
```

#### Database Mining
To populate the vector database with repository context, run:
```bash
mempalace mine /path/to/repository
```
*Note: Make sure `.mempalaceignore` is defined in the target directories to avoid indexing virtual environments or build outputs.*

---

### 4. Griffe
`griffe` extracts Python API structure from AST and docstrings. ContextUnity uses it to regenerate the canonical API reference and compact agent repository map.

#### Installation
Install with `uv`:

```bash
uv tool install griffe
```

#### Generate Repository Map
To generate or update `docs/repo_map.txt`, `docs/reference/api/*`, and the planner JSON index:
```bash
# Run from the root of the contextunity repository
python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```
