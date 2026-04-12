---
name: code-standards
description: Use constantly during all coding tasks to ensure strict adherence to ContextUnity's 400-Line code scale, Pydantic type hardening, uv/mise toolchain execution, and exception propagation.
---

# Code Standards

All ContextUnity code must strictly adhere to these professional, high-grade coding standards. These are mandatory constraints for all agents and developers.

## 1. 400-Line Code Scale
Files must never exceed **400 lines**. If a file grows beyond this limit, immediately split it into modular sub-packages.
- **Do not** use generic `helpers/` or `utils/` directories. 
- Break large domains into explicit functional components (e.g., `cortex/steps/` for graph logic, `modules/providers/` for infrastructure).

## 2. Hardened Typisation & Contracts
- **NO `Any`**. `typing.Any` is strictly forbidden across service boundaries.
- **ContextUnit Protocol**: All inter-service gRPC communication MUST use the `ContextUnit` envelope. Do not invent domain-specific protobuf messages.
- **Pydantic vs TypedDict**: Use explicit Pydantic models for runtime validation of internal entities. Use `TypedDict` for lightweight, JSON-shaped API responses and state objects.

## 3. Toolchain & Environment
- **Use `uv` for execution**: Ensure that all linting, formatting, and testing rely on `uv` (`uv run ruff check .`, `uv run ruff format .`, `uv run pytest`).
- **`mise` for tasks**: Use `mise run` for orchestrated project tasks (like proto compilation) defined in `.mise.toml`.
- **Zero Warnings**: Code MUST pass strict ruff compliance before any commit.

## 4. Professional High-Grade Code
- **Centralized Error Handling**: Never subclass a bare `Exception`. All service exceptions MUST inherit from `contextcore.exceptions.ContextUnityError`.
- **Structural Verify**: Always verify against existing ecosystem patterns. If there is an established way to do something (e.g., using `@register_graph`), use it.
- **Security & Observability First**:
  - Never use raw `os.environ`; always use `SharedConfig` or `SharedSecurityConfig`.
  - Always enforce `ContextToken` interceptor scopes at service boundaries.
  - Never use standard `logging`. Always use `get_context_unit_logger` for `trace_id` propagation and `safe_log_value` for secret redaction.