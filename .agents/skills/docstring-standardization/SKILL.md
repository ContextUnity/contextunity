---
name: docstring-standardization
description: "Use this skill to inspect, format, and improve Python docstrings to conform to the project's Google-style documentation standard."
---

# Docstring Standardization Skill

Use this skill when writing new code or refactoring existing code to ensure all Python docstrings adhere to the ContextUnity Google-style format.

## 0. Decomposition boundary

Do not rewrite, shorten, or standardize an existing docstring in a
behavior-preserving file split. Move it verbatim with its function, method, or
class. Docstring cleanup changes Griffe-backed repository-map counts and review
evidence, so it must be an explicitly scoped documentation change or a separate
commit after split parity. This skill applies immediately only to genuinely new
public interfaces.

## 1. General Guidelines
- Always write docstrings for public classes, methods, functions, and modules.
- Use triple double-quotes (`"""`).
- Keep a single-line summary short and concise, followed by an empty line and a detailed description if necessary.

## 2. Docstring Sections
Use the following standard sections in order:

### Args
Document all function/method parameters. Format:
```text
Args:
    parameter_name (parameter_type): Detailed description of the parameter's role.
        Indented additional context if needed.
```

### Returns
Document the return value. Omit for `__init__` or methods returning `None` unless clarity is needed. Format:
```text
Returns:
    return_type: Description of what is returned.
```

### Raises
Document all explicitly raised exceptions (including custom ContextUnity exceptions) and the conditions under which they occur. Format:
```text
Raises:
    ExceptionClass: Description of when this exception is raised.
```

### Examples / Usage
Provide usage examples for complex APIs, using double colons to start code blocks. Format:
```text
Example::

    from contextunity.core.tokens import get_brain_service_token
    token = get_brain_service_token("router")
```

## 3. Checklist for Docstring Quality
1. **Accurate Types**: Double-check parameters and return types in docstrings against the actual Python type annotations (e.g. `dict[str, Any]`, `str | None`).
2. **Document Exceptions**: Read the body of the function/method and identify all `raise` statements. Ensure each of them is documented in the `Raises:` section.
3. **No Redundancy**: Avoid generic docstrings like "Init method" or "Setter function". Describe the actual side effects, constraints, or invariants.
4. **Regenerate Repo Map**: After public docstring or signature changes, run:
   ```bash
   python .agents/skills/repo-map/scripts/generate_repo_map.py
   ```
