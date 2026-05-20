# Mutation Testing (pytest-gremlins) Runbook

This document describes how to execute, configure, and interpret mutation testing within the ContextUnity ecosystem using `pytest-gremlins`.

---

## Overview
Mutation testing is the **quality gate** for all ContextUnity services. By injecting minor faults ("mutations") into code and verifying that tests fail, mutation testing ensures that test suites are actually validating code behavior.

---

## Running Mutation Tests

### 1. Manual Execution
To run mutation tests on a single service with caching and parallelism enabled:
```bash
# Single service — full run with caching + parallel
pytest --gremlins --gremlin-cache --gremlin-parallel --gremlin-workers=4 \
       --gremlin-batch --gremlin-executor=fork --gremlin-report=console \
       -o "addopts=" -q services/shield/tests/
```

### 2. Run for Uncommitted Changes
To run mutation tests only for changed services (e.g., during local pre-push checks):
```bash
scripts/gremlins-changed.sh
```

### 3. Generate HTML Reports
To generate an HTML report for visual analysis of zapped and surviving mutants:
```bash
pytest --gremlins --gremlin-cache --gremlin-parallel --gremlin-workers=4 \
       --gremlin-batch --gremlin-executor=fork --gremlin-report=html \
       -o "addopts=" -q services/shield/tests/
```

---

## Interpreting Results

| Status | Meaning | Action |
|--------|---------|--------|
| **Zapped** (killed) | Test detected the mutation (assert failed) | ✅ Good |
| **Survived** | Mutation did not break any test | Write tests specifically covering the mutated logic, or classify as equivalent |
| **Error** | Mutation caused an import or interpreter runtime error | Usually equivalent — verify manually |

---

## Performance Tuning & Optimizations

- **Cold run**: ~2 min per 500 mutants (4 workers, Linux).
- **Cached run**: ~8 seconds when no code changes are made.
- **Coverage-guided execution**: Automatically runs only the test cases that cover the mutated lines of code, reducing run times by ~90%.

### Key Flags
- `--gremlin-cache`: Skip zapping unchanged code on re-runs.
- `--gremlin-parallel` + `--gremlin-workers=N`: Parallel mutant execution.
- `--gremlin-batch`: Process mutants in batches to reduce subprocess overhead.
- `--gremlin-executor=fork`: Use Linux fork-based test isolation (fastest).
