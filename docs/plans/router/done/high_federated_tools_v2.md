# Federated Tools v2 — Class-Based Toolkits

> **Status**: COMPLETED
> **Created**: 2026-04-17
> **Priority**: MEDIUM
> **Scope**: `packages/core` (SDK), `packages/core` (manifest models)

**Master Plan:** [Unified Graph Architecture](./high_unified_graph_architecture.md)

---

## 1. Problem

Commerce has 35 `@federated_tool` handlers across 11 files. Each tool requires a 2-line manifest entry (name + full dotted handler path). Three pain points:

1. **Verbosity** — 70 lines of handler paths across 5 graphs. Adding tool = edit Python + YAML.
2. **Brittleness** — handler is raw string. No autocomplete, no import validation. Typo → silent runtime failure.
3. **No grouping** — tools are flat functions. No cohesion. Gardener tools scattered, no way to say "give graph X all gardener tools except Y."
4. **No per-tool config** — all tools share same timeout/retry. Can't say "export=60s, deterministic_pass=10s."

---

## 2. Proposal — Toolkit Classes

### 2.1 Core Concept

Group tools into classes. Class name = toolkit identity. Manifest references class name only — SDK auto-discovers via `__init_subclass__` registry.

```python
# commerce/mcp/tools/gardener.py
from contextunity.core.sdk import FederatedToolkit, tool


class GardenerTools(FederatedToolkit):
    """Gardener graph tools — taxonomy normalization pipeline."""

    @tool(timeout=60, retries=3)
    async def export_products_for_normalization(self, brand: str = "", limit: int = 50) -> dict:
        products = await get_dealer_products(brand=brand, limit=limit)
        return {"products": products, "count": len(products)}

    @tool(timeout=10)
    async def run_deterministic_pass(self, product_ids: list[int]) -> dict:
        results = await update_dealer_products(product_ids)
        return {"updated": len(results)}

    @tool(timeout=30)
    async def update_normalized_products(self, items: list[dict]) -> dict:
        ...

    @tool(timeout=15)
    async def export_normalized_examples(self, source: str) -> dict:
        ...
```

### 2.2 Manifest — Class Name Only

```yaml
# contextunity.project.yaml
router:
  # Global toolkits — available to ALL graphs in this manifest
  toolkits:
    - GardenerTools
    - EnrichmentTools

  graph:
    gardener:
      template: "yaml:gardener"
      # No federated_tools needed — inherits from global toolkits

    enricher:
      template: "yaml:enricher"
      # Per-graph override: different timeout, exclude a tool
      toolkits:
        - name: EnrichmentTools
          exclude: ["get_enrichment_status"]
          overrides:
            export_product_for_enrichment:
              timeout: 120

    rlm_bulk_matcher:
      template: "yaml:rlm_bulk_matcher"
      # Graph-specific toolkit not needed globally
      toolkits:
        - MatcherTools
```

### 2.3 Rules

1. **Class name is the identity** — no full module path needed. `GardenerTools` not `contextunity.commerce.mcp.tools.gardener.GardenerTools`.
2. **Global `toolkits:` on RouterSection** — available to every graph automatically.
3. **Per-graph `toolkits:`** — can add graph-specific toolkits, exclude individual tools, override configs.
4. **Per-graph `exclude:`** — suppress specific tools by name for a graph that doesn't need them.
5. **Merge order**: global toolkit + per-graph toolkit. Per-graph overrides win. Excludes remove.
6. **`ctx` injection** — `self.ctx` provides `FederatedToolCallContext` (tenant, caller info).
7. **Backward compat** — old `federated_tools: dict` format still works alongside `toolkits:`.

---

## 3. Architecture

### 3.1 Auto-Registration via `__init_subclass__`

```python
# packages/core/src/contextunity/core/sdk/toolkit.py
from contextunity.core.exceptions import ContextUnityError


class ToolkitResolutionError(ContextUnityError):
    """Raised when toolkit resolution fails (unknown name, duplicate, etc.)."""


class FederatedToolkit:
    """Base class for federated tool groups.

    Subclasses auto-register via __init_subclass__.
    Methods decorated with @tool become federated tools.
    Supports inheritance: class MatcherTools(GardenerTools) inherits parent tools.
    """

    _registry: ClassVar[dict[str, type[FederatedToolkit]]] = {}

    def __init_subclass__(cls, stateful: bool = False, **kwargs):
        super().__init_subclass__(**kwargs)
        cls._stateful = stateful
        name = cls.__name__
        if name in cls._registry:
            raise ToolkitResolutionError(
                f"Toolkit '{name}' already registered by {cls._registry[name].__module__}"
            )
        cls._registry[name] = cls

    @classmethod
    def resolve(cls, name: str) -> type[FederatedToolkit]:
        """Resolve toolkit by class name."""
        if name not in cls._registry:
            registered = ", ".join(sorted(cls._registry))
            raise ToolkitResolutionError(
                f"Unknown toolkit '{name}'. Registered: [{registered}]"
            )
        return cls._registry[name]

    @classmethod
    def discover_tools(cls) -> dict[str, ToolDefinition]:
        """Return all @tool methods with their configs.

        Walks MRO — inherited tools from parent toolkits are included.
        """
        tools = {}
        for attr_name in dir(cls):  # dir() walks MRO
            method = getattr(cls, attr_name)
            if hasattr(method, "_tool_config"):
                tools[method._tool_name] = ToolDefinition(
                    name=method._tool_name,
                    fn=method,
                    config=method._tool_config,
                )
        return tools

### 3.2 `@tool` Decorator

```python
# packages/core/src/contextunity/core/sdk/toolkit.py

class ToolConfig(BaseModel, frozen=True):
    """Per-tool runtime configuration."""
    timeout: int = Field(default=30, ge=1, le=600)
    retries: int = Field(default=2, ge=0, le=10)
    retry_policy: Literal["exponential", "linear", "none"] = "exponential"


def tool(
    name: str | None = None,
    *,
    timeout: int = 30,
    retries: int = 2,
    retry_policy: str = "exponential",
):
    """Mark a method as a federated tool.

    Name defaults to method name if not provided.
    """
    config = ToolConfig(timeout=timeout, retries=retries, retry_policy=retry_policy)

    def decorator(fn):
        fn._tool_name = name or fn.__name__
        fn._tool_config = config
        return fn

    return decorator
```

### 3.3 SDK Bootstrap Resolution

```
contextunity.project.yaml
    │
    ▼
SDK bootstrap
    │
    ├── Collect global toolkits: ["GardenerTools", "EnrichmentTools"]
    │
    ├── For each graph:
    │     1. Start with global toolkit tools
    │     2. Add per-graph toolkit tools
    │     3. Apply excludes (remove by tool name)
    │     4. Apply overrides (merge ToolConfig)
    │     5. Result: dict[str, ManifestFederatedToolBinding]
    │
    ├── Instantiate toolkit classes → bind ctx
    ├── Build tool_handler from resolved tools (existing ToolRegistry path)
    │
    ▼
RegisterManifest → Router
    (Router receives canonical dict format — no changes needed)
```

**Router changes: zero.** SDK resolves class names → canonical `dict[str, ManifestFederatedToolBinding]` before the RegisterManifest bundle is sent. Router continues to validate `tool_binding` names against the flat dict.

### 3.4 Resolution Example

```python
# SDK resolves this manifest:
#   global toolkits: [GardenerTools]
#   enricher graph: toolkits: [{name: EnrichmentTools, exclude: ["get_enrichment_status"]}]

# For gardener graph → inherits global:
{
    "export_products_for_normalization": ManifestFederatedToolBinding(handler="auto:GardenerTools.export_products_for_normalization"),
    "run_deterministic_pass": ManifestFederatedToolBinding(handler="auto:GardenerTools.run_deterministic_pass"),
    "update_normalized_products": ManifestFederatedToolBinding(handler="auto:GardenerTools.update_normalized_products"),
    "export_normalized_examples": ManifestFederatedToolBinding(handler="auto:GardenerTools.export_normalized_examples"),
}

# For enricher graph → global + per-graph with exclude:
{
    "export_products_for_normalization": ...,  # from GardenerTools (global)
    ...
    "export_product_for_enrichment": ...,      # from EnrichmentTools
    "update_enriched_product": ...,            # from EnrichmentTools
    # "get_enrichment_status" excluded
}
```

---

## 4. Manifest Models

### 4.1 Toolkit Reference

```python
# packages/core/src/contextunity/core/manifest/models.py

class ToolkitOverride(BaseModel):
    """Per-tool config override within a toolkit reference."""
    model_config = ConfigDict(extra="forbid")
    timeout: int | None = None
    retries: int | None = None
    retry_policy: Literal["exponential", "linear", "none"] | None = None


class ToolkitRef(BaseModel):
    """Reference to a FederatedToolkit class with optional overrides."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=128)
    exclude: list[str] | None = None
    overrides: dict[str, ToolkitOverride] | None = None


class RouterSection(BaseModel):
    ...
    # Global toolkits — available to all graphs
    toolkits: list[str | ToolkitRef] | None = None
    graph: dict[str, RouterGraph]
```

### 4.2 Per-Graph Toolkit

```python
class RouterGraph(BaseModel):
    ...
    # Per-graph toolkits (additive to global, with exclude/override support)
    toolkits: list[str | ToolkitRef] | None = None
    # Legacy format still works
    federated_tools: dict[str, ManifestFederatedToolBinding] = Field(default_factory=dict)
```

### 4.3 Shorthand

Both forms valid in YAML:

```yaml
# Short — just class name (no exclude/override)
toolkits:
  - GardenerTools

# Full — with exclude and overrides
toolkits:
  - name: EnrichmentTools
    exclude: ["get_enrichment_status"]
    overrides:
      export_product_for_enrichment:
        timeout: 120
```

Pydantic union `str | ToolkitRef` handles both.

---

## 5. Commerce Migration Example

### Before (current — 30 lines of handler paths)

```yaml
router:
  graph:
    gardener:
      template: "yaml:gardener"
      federated_tools:
        export_products_for_normalization:
          handler: "contextunity.commerce.mcp.tools.gardener.export_products_for_normalization"
        run_deterministic_pass:
          handler: "contextunity.commerce.mcp.tools.gardener.run_deterministic_pass"
        update_normalized_products:
          handler: "contextunity.commerce.mcp.tools.gardener.update_normalized_products"

    enricher:
      template: "yaml:enricher"
      federated_tools:
        export_product_for_enrichment:
          handler: "contextunity.commerce.mcp.tools.enrichment.export_product_for_enrichment"
        update_enriched_product:
          handler: "contextunity.commerce.mcp.tools.enrichment.update_enriched_product"

    writer:
      template: "yaml:enricher"
      federated_tools:
        export_product_for_enrichment:
          handler: "contextunity.commerce.mcp.tools.enrichment.export_product_for_enrichment"
        update_enriched_product:
          handler: "contextunity.commerce.mcp.tools.enrichment.update_enriched_product"

    rlm_bulk_matcher:
      template: "yaml:rlm_bulk_matcher"
      federated_tools:
        run_brand_matching_loop:
          handler: "contextunity.commerce.modules.matcher.rlm_bulk.handlers.run_brand_matching_loop"
```

### After (toolkit classes — 8 lines)

```yaml
router:
  toolkits:
    - GardenerTools
    - EnrichmentTools

  graph:
    gardener:
      template: "yaml:gardener"
      # Inherits GardenerTools from global — done

    enricher:
      template: "yaml:enricher"
      # Inherits EnrichmentTools from global — done

    writer:
      template: "yaml:enricher"
      # Same EnrichmentTools, different template config — done

    rlm_bulk_matcher:
      template: "yaml:rlm_bulk_matcher"
      toolkits:
        - MatcherTools  # Only needed for this graph
```

**30 lines → 8 lines.** And adding a new tool = add a method to the class. Zero manifest changes.

---

## 6. Implementation

### Phase 1: Core SDK — `FederatedToolkit` base class + `@tool`

**Files**: `packages/core/src/contextunity/core/sdk/toolkit.py` (new)

- [x] **1.1** `ToolConfig` Pydantic model (frozen, bounded)
- [x] **1.2** `@tool` decorator — attaches `_tool_name` + `_tool_config` to method
- [x] **1.3** `FederatedToolkit` base — `__init_subclass__` auto-registry, `discover_tools()`, `resolve(name)`
- [x] **1.4** `self.ctx` injection — `FederatedToolCallContext` bound at instantiation
- [x] **1.5** Wire into `ToolRegistry.build_handler()` — toolkit methods → unified handler
- [x] **1.6** Export from `contextunity.core.sdk`: `FederatedToolkit`, `tool`, `ToolConfig`
- [x] **1.7** Tests: registration, discovery, name collision, ctx injection

### Phase 2: Manifest models — `ToolkitRef` + `RouterSection.toolkits`

**Files**: `packages/core/src/contextunity/core/manifest/models.py`

- [x] **2.1** `ToolkitOverride` model
- [x] **2.2** `ToolkitRef` model (name, exclude, overrides)
- [x] **2.3** `RouterSection.toolkits: list[str | ToolkitRef] | None`
- [x] **2.4** `RouterGraph.toolkits: list[str | ToolkitRef] | None`
- [x] **2.5** Backward compat: `federated_tools` dict still works alongside `toolkits`
- [x] **2.6** Tests: shorthand parsing, union discrimination, exclude + override validation

### Phase 3: SDK resolution — toolkit → canonical dict

**Files**: `packages/core/src/contextunity/core/sdk/bootstrap/helpers.py`

- [x] **3.1** `_resolve_toolkits()` — global + per-graph merge, exclude, override
- [x] **3.2** Output: `dict[str, ManifestFederatedToolBinding]` (canonical format Router expects)
- [x] **3.3** Wire into `register_and_start()` flow
- [x] **3.4** Tests: merge order, exclude removes, override wins, backward compat with dict

### Phase 4: Per-tool timeout/retry in BiDi dispatch

**Files**: `packages/core/src/contextunity/core/sdk/streaming/bidi.py`

- [x] **4.1** `ToolConfig` → `asyncio.wait_for()` wrapper
- [x] **4.2** Retry loop per tool config
- [x] **4.3** Tests: timeout fires, retry works

### Phase 5: Commerce migration

- [x] **5.1** Convert `gardener.py` → `GardenerTools(FederatedToolkit)`
- [x] **5.2** Convert `enrichment.py` → `EnrichmentTools(FederatedToolkit)`
- [x] **5.3** Convert matcher handlers → `MatcherTools(FederatedToolkit)`
- [x] **5.4** Update Commerce `contextunity.project.yaml` to `toolkits:` format
- [x] **5.5** Validate: Router receives identical bundle
- [x] **5.6** Validate: old `@federated_tool` flat functions still work (backward compat)

### Phase 6: Documentation

- [x] **6.1** Update Astro docs: `docs/website/src/content/docs/router/bidi-execution.md` — add Toolkit section
- [x] **6.2** Update `services/router/AGENTS.md` — Toolkit golden path
- [x] **6.3** Update `services/router/README.md` — mention toolkits in Tool Integration section
- [x] **6.4** Update `.agents/skills/contextunity_router_internals/SKILL.md` — toolkit reference
- [x] **6.5** Update `packages/core/README.md` — SDK exports
- [x] **6.6** Update `examples/plugins/README.md` — add toolkit example (directory deprecated, omitted)

---

## 7. Comparison

| Aspect | v1 (current) | v2 (toolkits) |
|:-------|:-------------|:-------------|
| Tool identity in manifest | Full dotted handler path | Class name only |
| Grouping | None (flat functions) | Class = cohesive group |
| Per-tool config | Not possible | `@tool(timeout=60)` |
| Exclude per graph | Not possible | `exclude: ["tool_name"]` |
| Override per graph | Not possible | `overrides: {tool: {timeout: 120}}` |
| Global scope | Not possible | `RouterSection.toolkits` |
| Adding new tool | Edit Python + YAML | Edit Python only |
| Router-side changes | N/A | None |
| Backward compat | N/A | ✅ Old `federated_tools:` dict still works |

---

## 8. Backward Compatibility

Toolkits are **additive**. Existing flat `@federated_tool` pattern works unchanged:

```python
# This still works — no class needed for 1-2 tools
from contextunity.core.sdk import federated_tool

@federated_tool("medical_sql")
def execute_sql(sql: str, *, ctx) -> dict:
    return run_query(sql)
```

```yaml
# This still works in manifest
federated_tools:
  medical_sql:
    handler: "myproject.tools.execute_sql"
```

**When to use what:**

| Scenario | Use |
|:---------|:----|
| 1-2 standalone tools | `@federated_tool("name")` — flat function, explicit handler in manifest |
| 3+ related tools | `FederatedToolkit` class — grouped, auto-discovered, class name in manifest |
| Mixed project | Both patterns coexist in same manifest (`federated_tools:` + `toolkits:`) |

---

## 9. Naming: `@tool` vs `@federated_tool`

Two decorators, two contexts:

| Decorator | Where | What it does |
|:----------|:------|:-------------|
| `@federated_tool("name")` | Standalone function | Registers directly into `ToolRegistry`. Used with `federated_tools:` dict in manifest. |
| `@tool(timeout=60)` | Method on `FederatedToolkit` | Marks method for class-level discovery. Name defaults to method name. Used with `toolkits:` in manifest. |

```python
# Standalone — @federated_tool (unchanged from v1)
@federated_tool("medical_sql")
def execute_sql(sql: str, *, ctx) -> dict: ...

# Toolkit — @tool (new in v2)
class MedicalTools(FederatedToolkit):
    @tool(timeout=30)
    async def execute_sql(self, sql: str) -> dict: ...

    @tool(timeout=10)
    async def validate_result(self, result: dict) -> dict: ...
```

Both end up in the same `ToolRegistry.build_handler()` → same BiDi dispatch. SDK bridges toolkit methods into the registry during bootstrap.

---

## 10. Resolved Design Decisions

| # | Question | Decision | Rationale |
|:--|:---------|:---------|:----------|
| 1 | `ctx` access pattern | `self.ctx` on toolkit instance | Cleaner than kwarg. Toolkit is instantiated once per session with `ctx` bound. Flat `@federated_tool` keeps `ctx` kwarg for backward compat. |
| 2 | Toolkit inheritance | ✅ Allowed | `class MatcherTools(GardenerTools)` inherits parent tools. `discover_tools()` walks MRO via `dir()`. Useful for composing related pipelines. |
| 3 | Name collision | Namespace prefix | If `GardenerTools.export_products` and `EnrichmentTools.export_products` collide on same graph → SDK raises `ToolkitResolutionError`. Tool names are globally unique within a graph's resolved tool set. |
| 4 | Stateful toolkits | Configurable, default stateless | `class MyTools(FederatedToolkit, stateful=True)` → single instance per session, reused across calls. Default `stateful=False` → fresh instance per call. Risks of stateful: memory leaks, thread safety, harder testing. Pros: DB connection reuse, cross-call caching. |
| 5 | Discovery guarantee | Same as current bootstrap | `bootstrap_django()` / `bootstrap_standalone()` already import project tool modules (`import chat.tools`). Same pattern imports toolkit modules → triggers `__init_subclass__` registration. |
| 6 | Exceptions | `ToolkitResolutionError(ContextUnityError)` | Per AGENTS.md: all exceptions inherit `ContextUnityError`. Covers: unknown toolkit, duplicate name, name collision. |

---

## 11. Evaluation

### Strengths
- **Dramatic manifest reduction** — 30→8 lines for Commerce. Zero YAML change when adding tools.
- **Natural grouping** — related tools live together. Class = documentation + cohesion.
- **Exclude/override** — surgical control per graph without touching Python.
- **Zero Router changes** — SDK resolves before RegisterManifest. Clean separation.
- **Backward compat** — flat `@federated_tool` still works. No migration forced.

### Risks
- **`__init_subclass__` magic** — harder to debug registration order issues. Mitigated by clear error messages from `ToolkitResolutionError`.
- **Migration effort** — 35 tools → ~4 toolkit classes. Moderate effort, but can be done incrementally (one module at a time, flat functions still work).
- **Import ordering** — toolkit modules must be imported before resolution. Same constraint as current `@federated_tool`. No new risk.
- **Two decorator APIs** — `@tool` + `@federated_tool`. Acceptable: different contexts (class method vs standalone), clear documentation.

### Verdict
Solid plan for Commerce scale (35+ tools, 5 graphs). Flat `@federated_tool` handles small projects (1-2 tools) without forcing a class. The design is additive — nothing breaks, migration is optional and incremental.

---

## 12. Files to Change

| File | Layer | Change |
|:-----|:------|:-------|
| `packages/core/.../sdk/toolkit.py` | SDK (new) | `FederatedToolkit`, `@tool`, `ToolConfig`, `ToolkitResolutionError`, auto-registry |
| `packages/core/.../sdk/__init__.py` | SDK | Export `FederatedToolkit`, `tool`, `ToolConfig` |
| `packages/core/.../sdk/tools.py` | SDK | Bridge: toolkit tools → `ToolRegistry` |
| `packages/core/.../exceptions.py` | Core | `ToolkitResolutionError(ContextUnityError)` |
| `packages/core/.../manifest/models.py` | Manifest | `ToolkitRef`, `ToolkitOverride`, `RouterSection.toolkits`, `RouterGraph.toolkits` |
| `packages/core/.../sdk/bootstrap/helpers.py` | SDK | `_resolve_toolkits()`, wire into bundle generation |
| `packages/core/.../sdk/streaming/bidi.py` | SDK | Per-tool timeout/retry |
| `docs/website/.../router/bidi-execution.md` | Docs | Toolkit section |
| `services/router/AGENTS.md` | Docs | Golden path |
| Router service code | — | Zero changes |
