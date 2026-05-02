---
name: platform-boundary
description: Enforces the absolute boundary between contextunity.* platform packages and project-level domain logic (projects/*). Use when building or reviewing any package code.
---

# No Business Logic in Packages

## Rule: NEVER put business-specific values in package code

### What is Business Logic?
- **Project names** ("Pink Pony", "Traverse", "ValuesInAction")
- Tenant names ("pinkpony", "traverse", "mycompany")
- Domain-specific defaults (Ukrainian product types, specific categories)
- Customer data (API keys, URLs, endpoints)
- Locale-specific strings (prompt examples in specific languages)

### Where Business Logic Belongs
- **Environment variables** (`.env`, deployment config)
- **Config files** (TOML, YAML in deployment, NOT in package)
- **Database** (taxonomy tables, knowledge base)
- **External files** loaded at runtime (prompts/, ontology/)
- **`projects/` folder** (project-specific code lives ONLY there)

### Project Names Rule

❌ **FORBIDDEN** in core components:
```python
# In cu/router/cortex/graphs/news_engine/...
prompt = "You are the Showrunner for Pink Pony News Agency..."  # NO!
tenant_id = "pinkpony"  # NO!
```

✅ **CORRECT**:
```python
# Use placeholders or config
prompt = "You are the Showrunner for {agency_name}..."
tenant_id = config.tenant_id  # From environment/config

# Project-specific values in projects/pinkpony/
# pinkpony/config.py
AGENCY_NAME = "Pink Pony News Agency"
TENANT_ID = "pinkpony"
```

### Examples

❌ **WRONG** (in package code):
```python
class GardenerConfig:
    tenant_id: str = "traverse"  # Business-specific!

system_prompt = """
product_type = Куртка, Штани, Рюкзак  # Domain-specific examples!
"""
```

✅ **CORRECT**:
```python
class GardenerConfig:
    tenant_id: str = ""  # Must be set via config

# Load prompts from external files
prompt_path = config.paths.prompts / "ner_extraction.txt"
system_prompt = prompt_path.read_text()

# Load examples from taxonomy DB
product_types = await db.query("SELECT name FROM taxonomy WHERE domain='product_type'")
```

### Folder Boundary

Project-specific code lives ONLY in:
```
projects/
├── pinkpony/      # Pink Pony specific code
├── traverse/      # Traverse specific code
└── medical/       # Medical Analyst specific code
```

Core services (contextrouter, contextbrain, contextworker, etc.) MUST be generic.

### Enforcement
1. Config classes have NO business defaults (empty string, 0, None)
2. Prompts use placeholders (`{agency_name}`) or load from files
3. Examples loaded from taxonomy/DB
4. Environment variables define deployment context
5. **Grep check**: `grep -r "ProjectName" context*` should return nothing

### Why?
- Packages are reusable across projects
- Business logic changes without code changes
- Security: no secrets in git
- i18n: no locale lock-in
- Clean separation of concerns
