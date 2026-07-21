# Grill With Docs Workflow

Use this workflow before starting any new feature design or large refactor to stress-test your assumptions against the project's existing domain models and documentation.

## Core Rules

1.  **Read Before Grilling**: Always run `contextunity-rescan-rule` first to ensure you have the most up-to-date context on the codebase state, active ADRs, and plans.
2.  **Socratic Review**: Ask yourself (or the user) pointed, one-at-a-time questions to stress-test the proposal. Do not proceed until you have explicit answers.
3.  **Durable Documentation**: As decisions are made, immediately update the glossary in `CONTEXT.md` or create a new ADR under `docs/architecture/adr/`.

## Grilling Checklist

### 1. Scope & Edge Cases
*   What is the absolute minimum scope required to prove the feature works?
*   What are the failure modes (e.g., database down, gRPC timeouts, invalid inputs)?
*   How should the system behave under each failure mode (e.g., fail closed, retry, fallback)?

### 2. Domain & Language Alignment
*   Does this introduction match the existing vocabulary in `CONTEXT.md`?
*   Are we introducing overlapping concepts (e.g., using "account" instead of the repository's standard "tenant")?
*   If new domain concepts are introduced, write them to `CONTEXT.md` first.

### 3. Boundary & Security Check
*   How does the `ContextToken` authorize this execution path?
*   What scopes are required?
*   Are database queries properly isolated by tenant?

## Execution Protocol

1.  **Draft the questions** in your thoughts or list them to the user.
2.  **Document answers** in the authoritative planner task/plan, or keep them in
    the current execution plan for non-roadmap work.
3.  **Update documentation** if the design deviates from or extends current patterns.
