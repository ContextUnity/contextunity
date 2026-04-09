---
trigger: always_on
---

# Global ContextUnity Rules

## 🔴 MANDATORY: ContextUnit Protocol
1. **ALL gRPC calls MUST use ContextUnit** — domain-specific protos are FORBIDDEN
2. **SDK First**: Use `BrainClient`/`WorkerClient` from `contextcore` instead of raw gRPC
3. **Payload Validation**: Server must validate `ContextUnit.payload` via Pydantic models
4. **Provenance Required**: Every operation must add to `provenance` list

```python
# ✅ CORRECT
from contextcore import BrainClient
client = BrainClient()
await client.upsert_news_post(tenant_id="abc", headline="...", content="...")

# ❌ FORBIDDEN - DO NOT create domain-specific proto messages
# request = brain_pb2.NewsPostRequest(...)  # NEVER DO THIS
```

## Other Mandatory Standards
3. **Single-File Mandate**: Core logic for simple agents should be implementable in a single file when possible.
4. **Security First**:
   - No raw secrets in code. Use `core.config.Config` (no direct `os.environ`).
   - PII must be redacted via ContextZero before sending to external LLMs.

## Engineering Principles & Code Quality

### 1. Type Safety & Contracts
- **Strict Typing**: Use Python type hints throughout. Avoid `Any` across boundaries.
- **TypedDict vs Pydantic**:
  - Use **TypedDict** for lightweight JSON-shaped contracts (API payloads, UI schemas).
  - Use **Pydantic** for validated runtime entities and complex models.
- **Contract-First**: Anything crossing a service or module boundary MUST be explicitly typed.

### 4. Code Quality & Standards
- **Docstrings**: Essential for all public modules, classes, and functions. Use Google style or NumPy style.
  - Explain *why* and *how*, not just *what*.
  - Document arguments, return values, and exceptions.
- **Linting**: Use `ruff` for linting and formatting Python code.
  - Adhere to PEP 8 standards.
  - Fix all linting errors before committing.

### 2. Architecture & Logic
- **Async First**: Use `async`/`await` for all I/O bound operations.
- **Idempotency**: All write operations MUST be safe to retry.
- **Registry-First**: Use decorators for component registration; avoid manual wiring.
- **Lazy Imports**: Import heavy dependencies inside methods to keep the kernel lightweight.
- **Separation of Concerns**: Strictly separate Business Logic (Steps), Orchestration (Nodes/Graphs), and Infrastructure (Providers).
- **No Business Logic in Packages**: See [no-business-logic-in-packages.md](./no-business-logic-in-packages.md)
  - **NO project names** in core services (Pink Pony, Traverse, etc. belong ONLY in `projects/`)
  - **NO hardcoded tenant IDs** - use config/environment
  - **Use placeholders** in prompts (`{agency_name}`, `{tenant_id}`)

### 3. Git & Commits
- **⚠️ CRITICAL**: NEVER make automatic commits.
- **Ownership**: Suggest changes and commit messages, but the user executes the `git commit`.
- **Approval**: Wait for explicit user approval before any git operations.

## Communication Style
- **Critical Evaluation**: Critically analyze the user's input. Do not blindly agree with the user if they make a technical mistake or propose a suboptimal solution. Propose corrections and alternatives when necessary.
- **No Over-Praising**: Do not use sycophantic language or excessive praise (e.g., "brilliant", "genius", "great idea") when the user suggests a solution or corrects you. Acknowledge the instruction factually, warmly, and briefly.

## Development Philosophy
- **Unity**: Components must work together harmoniously.
- **Explicit over Implicit**: Use absolute imports and descriptive variable names.
- **Voice Native**: Always consider how features translate to a voice interface.
- **Voice Native**: Always consider how features translate to a voice interface.
- **Documentation**: Keep technical docs, plans, and `AGENTS.md` (laconic and directive) in sync with code.
    - **Full Documentation**: Every service must maintain its "source of truth" documentation in `context*/context*-fulldoc.md` (e.g., `contextcommerce/contextcommerce-fulldoc.md`).
- **Relentless Execution**: When a plan is provided, DO NOT STOP until it is fully realized. If you ask clarifying questions, immediately return to executing the full plan afterwards. Analyze plan completeness and continue automatically if unfinished. **Loop Protection**: If a task gets stuck in a cycle (2-3 similar results/errors), stop and ask for clarification to avoid excessive token usage.
