# ContextWorker — Agent Instructions

Action layer: Temporal workflow execution, schedule registration, local tool execution, Router graph orchestration, and background job worker.

## Entry & Execution
- **Workspace**: `services/worker/`
- **Run gRPC**: `uv run python -m contextunity.worker`
- **Run Temporal**: `uv run python -m contextunity.worker --temporal`
- **Tests**: `uv run --package contextunity-worker pytest`
- **Lint**: `uv run ruff check .`

## Strict Boundaries & Sandboxing
1. **Infrastructure ONLY**: Worker provides workflow execution, task schedules, and queue management. It MUST NOT contain hardcoded domain business logic. Domain code must register its own workflows dynamically.
2. **Deterministic Workflows**: All code inside `@workflow.defn` decorated classes MUST be strictly deterministic.
   - **FORBIDDEN**: `datetime.now()`, `time.sleep()`, raw standard threads, random number generation (`random.random()`), filesystem access, network requests, or importing non-deterministic libraries.
   - **REQUIRED**: Use `workflow.now()`, `await workflow.sleep()`, and execute non-deterministic actions inside `@activity.defn` functions.
3. **Pydantic Configurations**: All dynamic schedules and workflow triggers pass configuration parameters validated via Pydantic schemas with `extra="forbid"`.
4. **ContextUnit Wrapper**: All gRPC triggers must accept inputs wrapped in the `ContextUnit` envelope.

## Temporal Activity Constraints
- **Activity Idempotency**: Since activities can fail and be retried, all activities MUST be idempotent (e.g. database upserts, idempotent API calls).
- **Execution Limits & Timeouts**: Every activity MUST specify an explicit `start_to_close_timeout` or `schedule_to_close_timeout`. Do not use infinite/default timeouts.
- **Activity Inputs**: Inputs/outputs of workflows and activities must be JSON-serializable dataclasses or Pydantic models.
