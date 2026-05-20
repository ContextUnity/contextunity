# Improve Codebase Architecture Workflow

Use this workflow during codebase cleanups, refactoring sessions, or after feature completion to combat software entropy and maintain clean architectural boundaries.

---

## 1. Core Abstractions: Deep vs. Shallow Modules

We adhere to John Ousterhout's design principles (*A Philosophy of Software Design*):
*   **Deep Modules**: Expose a simple, high-leverage interface that hides significant implementation complexity (e.g., a single gRPC endpoint handling multi-stage Temporal state transitions).
*   **Shallow Modules**: Expose a complex interface for relatively simple operations, forcing callers to coordinate internal details (e.g., multiple scattered helper functions for validating tokens and constructing gRPC metadata).

---

## 2. The Architectural Improvement Loop

Follow these five steps when identifying or addressing codebase friction:

### Step 1: Friction Identification
Conduct an organic exploration of the target module. Look for signs of "ball of mud" coupling:
*   Changes in one service require synchronized edits to multiple independent packages.
*   Understanding a single business concept requires bouncing between more than 3 files.
*   Writing unit tests requires mocking deep implementation details rather than public contracts.

### Step 2: Formulate "Deepening Opportunities"
List the modules causing friction. For each candidate, define:
1.  **Affected Modules**: Which files or services are coupled.
2.  **Nature of Coupling**: Why they are coupled (e.g., shared database schemas, leaked exceptions).
3.  **Target Design**: How a deeper interface can encapsulate this logic.

### Step 3: The Deletion Test
For any proposed helper module, ask: 
> *"If I delete this module entirely, does the rest of the application become cleaner and easier to reason about, or does it become more coupled?"*
*   If deleting the module reduces indirection and makes the implementation clearer, perform the deletion and merge the code inline.

### Step 4: Competing Interface Designs
Before writing any code, draft **2-3 alternative interfaces** for the deep module. For example:
*   **Design A (Simple)**: Minimalist parameters, highly opinionated defaults.
*   **Design B (Flexible)**: Configuration-driven, extensible plugin pattern.
*   **Design C (Ports & Adapters)**: Strict decoupling of business logic from transport (gRPC/HTTP/CLI).

Compare their trade-offs using a Markdown table detailing:
*   *Implementation Cost*
*   *Testability*
*   *Developer Experience (DX)*

### Step 5: Plan Promotion
Select the best interface design. Document the choice and build a concrete refactoring checklist:
*   If the change is small: Add it directly to `.agents/agent-run.md`.
*   If it involves cross-cutting service changes: Convert the checklist into executable Linear tasks using `/plan-to-issues`.

---

## 3. Mandatory Invariants

1.  **The 400-Line Limit**: No single source file may exceed **400 lines**. If it does, decompose it into a package structure, exposing the public interface via `__init__.py`.
2.  **Interface-Implementation Isolation**: Network, database, and transport layers (gRPC, HTTP, Temporal workflows) must only handle dispatching and payload validation. Core business logic must remain isolated in pure Python domain managers.
