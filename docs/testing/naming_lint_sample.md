---
title: "Naming Lint Sample"
doc_type: contract
---

# Naming Lint Sample

This serves as a golden sample for future AST/linting rules to enforce canonical terminology.

## Allowed (Canonical)
```python
class ContextUnit:
    pass

class ContextBrainClient:
    pass

class ShieldToken:
    pass
```

## Forbidden (Legacy/Ad-hoc)
```python
# ERROR: Use ContextUnit, not PromptTask
class PromptTask:
    pass

# ERROR: Use ContextBrainClient, not VectorDB
class VectorDB:
    pass

# ERROR: Use Extension, not Plugin
class SearchPlugin:
    pass
```
