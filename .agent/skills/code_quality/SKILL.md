---
description: How to run code quality checks (ruff, formatting, testing)
---

# Code Quality Verification Skill

This skill describes how to verify code quality across ContextUnity projects.

## Prerequisites

- `uv` package manager installed
- Project with `pyproject.toml` containing dev dependencies

## Steps

### 1. Sync Dev Dependencies

```bash
uv sync --group dev
```

### 2. Run Linting (Ruff Check)

```bash
# Check for lint errors
uv run ruff check .

# Auto-fix fixable errors
uv run ruff check --fix .
```

### 3. Run Formatting Check

```bash
# Check formatting without changing files
uv run ruff format --check .

# Apply formatting
uv run ruff format .
```

### 4. Run Tests

```bash
# Run all tests
uv run pytest tests/ -v --tb=short

# Run with coverage
uv run pytest tests/ -v --cov=src --cov-report=term-missing
```

### 5. Run Security Scan (Optional)

```bash
uv run bandit -r src -f json -o bandit-report.json
```

## Per-Project Commands

All projects follow the same pattern:

| Project | Directory | Test Command |
|---------|-----------|--------------|
| contextcore | `services/contextcore` | `uv run --package contextcore pytest` |
| contextbrain | `services/contextbrain` | `uv run --package contextbrain pytest` |
| contextrouter | `services/contextrouter` | `uv run --package contextrouter pytest` |
| contextworker | `services/contextworker` | `uv run --package contextworker pytest` |
| contextcommerce | `services/contextcommerce` | `uv run --package contextcommerce pytest` |

## CI Integration

All projects should have `.github/workflows/ci.yml` that runs:
1. `uv sync --group dev`
2. `uv run ruff check .`
3. `uv run ruff format --check .`
4. `uv run pytest tests/ -v` (or Django test for commerce)

## Common Issues

### "No module named 'pytest'"
Run `uv sync --group dev` first.

### "Failed to spawn: ruff"
Ensure ruff is in dev dependencies and run `uv sync --group dev`.

### Import errors in tests
Check that all required dependencies are in `[dependency-groups] dev` section.
