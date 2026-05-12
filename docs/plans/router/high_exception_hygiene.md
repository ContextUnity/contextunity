# Exception Hygiene — Platform-Wide Audit & Hardening
**Initiative**: Cross-service exception handling standardization
**Priority**: High
**Status**: 📋 Phase 0 Pending

## 1. Context & Goal

ContextUnity enforces a strict rule: **all exceptions MUST inherit from `ContextUnityError`**. Bare Python exceptions (`TypeError`, `ValueError`, `RuntimeError`, `KeyError`) leak implementation details and bypass the platform's error registry, gRPC error mapping, and observability pipeline.

Additionally, `except Exception` catch-all blocks silently swallow code bugs (`TypeError`, `AttributeError`, `KeyError`) that should propagate — making debugging significantly harder.

### Two problems to solve
1. **Bare `raise`**: Replace `TypeError`/`ValueError`/`RuntimeError`/`KeyError` with platform exceptions (`ConfigurationError`, `RouterLLMError`, `RouterPIIError`, etc.)
2. **Bare `except Exception`**: Narrow to specific exception types, or add re-raise guards for code bugs

## 2. Execution Steps

### Phase 0: Full Scan & Map (this plan)
- [ ] Scan ALL services (`router`, `brain`, `worker`, `shield`, `zero`, `view`) for bare `raise` violations
- [ ] Scan ALL services for `except Exception` patterns (catch-all swallows)
- [ ] Scan `packages/core` for violations (unlikely but verify)
- [ ] Scan `extensions/commerce` for violations
- [ ] Document findings as a table in this plan: file, line, current exception, recommended replacement, priority
- [ ] Review the map — confirm each violation actually needs fixing (some `ValueError` in Pydantic validators is correct, `AttributeError` in `__getattr__` is Python contract)
- [ ] Classify: fix now vs. accept with justification

### Phase 1: Router Cortex (partially done)
Already completed in session 2026-05-09:
- [x] `pii.py` — 5× `RuntimeError` → `RouterPIIError`
- [x] `builder.py` — `KeyError` → `RouterRegistryError`
- [x] `intent.py` — 2× `ValueError` → `RouterLLMError`
- [x] `no_results.py` — `TypeError` → `RouterLLMError`
- [x] `visualize.py` — 2× `ValueError` → `ConfigurationError`
- [x] `orchestrator.py` — `ValueError` → `ConfigurationError`
- [x] `cache.py` — 3× `except Exception` → `except (OSError, ConnectionError, ValueError)`
- [x] `prompt_generator.py` — 2× `except Exception` + re-raise guard for code bugs

Remaining in cortex (from audit):
- [ ] `services/dispatcher.py` — 2× `except Exception` (Redis init, state read)
- [ ] `services/redis_saver.py` — 3× `except Exception` (checkpoint ops)
- [ ] `services/graph/local.py` — 4× `except Exception` (file load)
- [ ] `subagents/spawner.py` — 1× `except Exception`
- [ ] `dispatcher_agent/nodes/trace.py` — 1× `except Exception` (Brain trace)
- [ ] `compiler/state.py` — 1× `except Exception` (data source validation)
- [ ] Silent `except Exception: pass` in platform_tools (7 locations) — add logger.debug

### Phase 2: Other Services
- [ ] Apply same patterns to `brain/`, `worker/`, `shield/`, `zero/`
- [ ] Apply to `extensions/commerce/`

### Phase 3: Enforcement
- [ ] Add ruff custom rule or pre-commit hook to flag bare `raise TypeError/ValueError/RuntimeError`
- [ ] Document in AGENTS.md lessons

## 3. Available Platform Exceptions

### Core (`contextunity.core.exceptions`)
| Exception | Use For |
|-----------|---------|
| `ConfigurationError` | Invalid config, missing keys, bad values |
| `SecurityError` | Auth/policy violations |
| `PlatformServiceError` | Inter-service communication failures |

### Router (`contextunity.router.core.exceptions`)
| Exception | Use For |
|-----------|---------|
| `RouterGraphBuilderError` | Compile-time graph structure errors |
| `RouterLLMError` | LLM capability/response errors |
| `RouterRetrievalError` | Brain/vector retrieval failures |
| `RouterToolTimeout` | Tool execution timeouts |
| `RouterStreamError` | Streaming failures |
| `RouterPIIError` | PII/anonymization failures |
| `RouterPluginError` | Plugin loading errors |
| `RouterRegistryError` | Registry lookup failures |
| `RouterPromptGenerationError` | Prompt template errors |
| `RouterWorkerError` | Worker/task failures |

## 4. Exception Catch Pattern

For `except Exception` blocks that must remain broad (resilience), use the re-raise guard:

```python
except (OSError, Exception) as e:
    if type(e) in (TypeError, AttributeError, KeyError):
        raise  # propagate code bugs
    logger.error("Operation failed: %s", e)
    return fallback
```

For I/O-specific catches (Redis, gRPC, file ops), narrow directly:

```python
except (OSError, ConnectionError, ValueError) as e:
    logger.debug("Redis op failed: %s", e)
```

## 5. Invariants
- `ValueError` inside Pydantic `@field_validator` is correct — Pydantic requires it
- `AttributeError` inside `__getattr__` is Python contract — must stay
- `NotImplementedError` in ABC abstractmethod is correct — must stay
- Platform tools that are resilience boundaries (graph node executors) may keep broad catches with re-raise guard
