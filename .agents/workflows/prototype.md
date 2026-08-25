# Prototyping Workflow

Use this workflow when you need to explore a new API, validate an implementation pattern, or experiment with a design without risking production stability.

## Core Rules

1.  **Throwaway Code**: Prototypes are by definition throwaway code. They must never be merged directly into the main service branches.
2.  **Sandbox Isolation**: All scratch scripts, experimental databases, and log files must reside strictly inside the workspace's scratch directory:
    `<appDataDir>/brain/<conversation-id>/scratch/`
3.  **No Production Secrets**: Never hardcode production API keys or tokens in prototype files. Use environment variables or temporary mock values.

## Prototyping Checklist

### 1. Build the Sandbox
*   Create a temporary Python file or bash script in the scratch directory.
*   Import dependencies using standard monorepo paths if needed, but run execution in isolation.

### 2. Validate Assumptions
*   Verify API response schemas, connection timeouts, or third-party library behaviors.
*   Use in-memory data structures (like SQLite `:memory:` or `dict`) to mock external state.

### 3. Transition to Production
Once the design pattern is validated:
1.  **Delete or Archive**: Leave the prototype file in the scratch directory for reference; do not check it into version control.
2.  **Production ingestion**: Translate the lessons into an approved architecture slice, then use the direct `builder` red-green-refactor loop for production files.
