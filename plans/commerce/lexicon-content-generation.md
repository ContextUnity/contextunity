# Lexicon: AI Content Generation for Products

**Status:** Implemented (Phase 1)  
**Service:** ContextRouter (Commerce subgraph)  
**Priority:** Medium  

## What

Lexicon is a LangGraph subgraph within the Commerce graph family that generates AI-powered content for products:
- SEO-optimized titles
- Marketing descriptions (150-300 words)
- Key feature lists
- SEO keywords
- Quality validation gates

## Architecture

```
contextrouter/cortex/graphs/commerce/lexicon/
├── __init__.py       # Exports: create_lexicon_subgraph, compile_lexicon_graph
├── graph.py          # LangGraph subgraph: analyze → generate → validate → write_results
├── state.py          # LexiconState (TypedDict), ContentRequest, GeneratedContent, ValidationResult
└── nodes.py          # Node implementations with contextcore.exceptions
```

### Flow
```
analyze_products → generate_content → validate_content → write_results → END
```

1. **analyze** — Fetches products from Brain via `BrainClient.get_products()`, builds `ContentRequest` objects
2. **generate** — Calls LLM with product data, parses structured JSON response into `GeneratedContent`
3. **validate** — Quality gates: title ≤ 80 chars, description ≥ 100 chars, features ≥ 2
4. **write_results** — Writes validated content to Brain via `BrainClient.update_enrichment()`

### Integration Points

**Commerce graph** (`commerce/graph.py`):
```python
workflow.add_node("lexicon", create_lexicon_subgraph())
# Triggered when intent="generate_content"
```

**PIM Chat** (`commerce/chat/nodes.py`):
```python
async def invoke_lexicon_node(state):
    graph = build_commerce_graph()
    result = await graph.ainvoke({"intent": "generate_content"})
```

**Runner** (`runners/commerce.py`):
```python
async def run_lexicon_extraction(tenant_id, text, domain):
    graph = compile_lexicon_graph()
    result = await graph.ainvoke(input_state)
```

### Exception Handling
- `ProviderError` (contextcore) — Brain connection/fetch failures
- `ModelError` (contextcore) — LLM generation failures (all products failed)
- Standard `except Exception` with error accumulation for partial failures

### State
```python
class LexiconState(TypedDict):
    tenant_id: str
    brain_url: str
    language: str             # uk, en, ru
    product_ids: List[int]
    requests: List[ContentRequest]
    generated: List[GeneratedContent]
    validation: List[ValidationResult]
    products_updated: int
    errors: List[str]
```

## Future Phases

- **Phase 2:** Multi-language support + translation node (uk → en, ru)
- **Phase 3:** Batch processing via Temporal workflow (`GenerateProductContentWorkflow`)
- **Phase 4:** A/B testing for prompt variants
- **Phase 5:** Image-aware descriptions (product photos as context)

## Out of Scope
- Image generation (separate feature)
- Price optimization (Commerce domain)
- Human review UI (ContextView / Gardener territory)
