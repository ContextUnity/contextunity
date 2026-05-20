# ContextUnity Environment & Tooling Setup

This document outlines the essential tools required to develop, search, and manage the ContextUnity workspace. Installing and configuring these utilities ensures optimal AI assistant performance, token-efficient file operations, and precise structural code manipulation.

---

## Required Tooling Summary

| Tool | Core Purpose | Scope | Primary Execution |
| :--- | :--- | :--- | :--- |
| **`ast-grep`** (`sg`) | Structural, AST-based code search & rewrite | Local CLI | `sg -p "my_pattern"` |
| **`lean-ctx`** | Token-efficient context engineering & caching | MCP Server | Integrated in agent system |
| **`mempalace`** | Persistent vector memory, agent diaries, and ADR search | MCP Server + Local CLI | `mempalace mine <dir>` |
| **`aider-chat`** | Terminal-based interactive coding & repository mapping | Local CLI | `aider --show-repo-map` |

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

### 4. aider-chat (`aider`)
`aider` is a terminal-based AI assistant. We use it to generate repository maps (compact summaries of class signatures, method parameters, and call structures ranked by PageRank importance) which can be fed to LLM contexts.

#### Installation
The recommended way to install `aider-chat` to avoid build backend conflicts is via **`uv`** (since ContextUnity is a `uv` workspace) or **`pipx`**:

*   **Recommended (`uv`)**:
    ```bash
    uv tool install aider-chat
    ```
*   **Alternative (`pipx`)**:
    ```bash
    pipx install aider-chat
    ```

#### Troubleshooting: Pip Backend / Setuptools Error
If you try to install `aider-chat` via raw `pip` and encounter this error:
```
pip._vendor.pyproject_hooks._impl.BackendUnavailable: Cannot import 'setuptools.build_meta'
```
This is because Python 3.12+ (including Python 3.13) no longer bundles `setuptools` by default in new virtual environments, but the package requires it as a build backend to compile wheels.

**To resolve this:**
1.  **Use `uv`** (as shown above) which bypasses this entirely.
2.  Or pre-install setuptools before installing `aider`:
    ```bash
    pip install --upgrade pip setuptools build
    pip install aider-chat
    ```

#### Troubleshooting: Python 3.13 "No module named 'audioop'" Error
If you run `aider` under Python 3.13 and encounter:
```
ModuleNotFoundError: No module named 'audioop'
```
This happens because the legacy `audioop` module was completely removed from the standard library in Python 3.13, but `pydub` (a dependency of `aider`) still attempts to import it.

**To resolve this:**
Inject the backported `audioop-lts` library into Aider's environment:
*   **If using `uv`**:
    ```bash
    uv tool install aider-chat --with audioop-lts --force
    ```
*   **If using `pip` / virtualenv**:
    ```bash
    pip install audioop-lts
    ```

#### Generate Repository Map
To generate or update the PageRank-ranked repository map of your workspace to a text file for context injection (offline, without requiring a real API key):
```bash
# Run from the root of the contextunity repository
OPENAI_API_KEY=dummy aider --show-repo-map > docs/repo_map.txt
```
