# No Business Logic in Packages

This document defines the absolute architectural boundary between generic ContextUnity platform packages and project-level domain logic.

## The Rule: NEVER put business-specific values in package code

All packages under `packages/` and core services under `services/` (such as `contextrouter`, `contextbrain`, `contextworker`, etc.) must remain completely generic.

### What is Business Logic?
- **Project names** (for example, a customer or deployment name)
- **Tenant names** (for example, `tenant-a`)
- **Domain-specific defaults** (Ukrainian product types, specific categories)
- **Customer data** (API keys, URLs, endpoints)
- **Locale-specific strings** (prompt examples in specific languages)

### Where Business Logic Belongs
- **Environment variables** (`.env`, deployment config)
- **Config files** (TOML, YAML in deployment, NOT in packages)
- **Database** (taxonomy tables, knowledge base)
- **External files** loaded at runtime (prompts/, ontology/)
- **`projects/` folder** (project-specific code lives ONLY there)

## Project Names Rule

❌ **FORBIDDEN** in core components:
```python
# In a platform Router graph
prompt = "You are the assistant for Example Customer..."  # NO!
tenant_id = "customer-a"  # NO!
```

✅ **CORRECT**:
```python
# Use placeholders or config
prompt = "You are the Showrunner for {agency_name}..."
tenant_id = config.tenant_id  # From environment/config

# Project-specific values in the project/deployment repository
AGENCY_NAME = "Example Customer"
TENANT_ID = "customer-a"
```

## Examples

❌ **WRONG** (in package code):
```python
class GardenerConfig:
    tenant_id: str = "customer-a"  # Business-specific!

system_prompt = """
product_type = Jacket, Trousers, Backpack  # Domain-specific examples!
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

## Repository boundary

Project-specific code and deployment values live in the owning project or
deployment repository/configuration, not in `packages/` or core `services/`.

## Enforcement Checklist
1. Config classes have NO business defaults (empty string, 0, None)
2. Prompts use placeholders (`{agency_name}`) or load from files
3. Examples loaded from taxonomy/DB
4. Environment variables define deployment context
5. **Grep check**: `grep -r "ProjectName" context*` should return nothing
