# Search Data Source Re-architecture

**Initiative**: Modularize Web Search as a distinct Data Source type
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal

Currently, web search in the Router graph is hardcoded as an *intent* (`rag_and_web`, `web_search`) and implemented as a singleton node (`router_web_search`) reading directly from its own `node.config`.
This violates the new universal fan-out architecture where retrievers are defined dynamically via `config.data_sources` (e.g., `vector`, `sql`), allowing multiple retrievers of the same type (e.g. multiple vector DBs) to run in parallel.

**Goal**: Split RAG intent from web search execution. Web Search becomes just another `data_source` of type `web`. The `router_web_search` platform tool must be refactored to read its provider configuration locally from its specific data source binding, exactly like `router_retrieve` does.

## 2. Invariants & Migration Path

### Intent Separation
1. Remove `rag_and_web` and `web_search` specific intents entirely from `detect_intent`.
2. The user query conveys a generic "need for information" (`rag`).
3. The LLM `detect_intent` uses the `selected_sources` mechanism to choose the appropriate active data source (whether it is an internal vector DB or an external web search).

### Data Source Configuration
The user should be able to define web search within `data_sources` in the graph manifest:
```yaml
config:
  data_sources:
    - binding: "company_wiki"
      type: "vector"
    - binding: "google_global_search"
      type: "web"
      provider: "google"
      max_results: 5
    - binding: "searchapi_stub"
      type: "web"
      provider: "serper"
```
The node will then evaluate `__source_binding__` inside the `Send` payload to read the correct source dictionary during fan-out.

### Platform Tool Node Refactoring (`platform_tools/web_search.py`)
1. Read the `__source_binding__` from state (passed by `Send` fan-out).
2. Look up the specific data source configuration in `state["config"]["data_sources"]`.
3. Extract `provider`, `max_results`, and `search_kwargs` dynamically from the source config, instead of the static `node_config`.
4. Make execution flexible and pluggable: keep the `google` implementation (using `langchain_google_community`), and implement stubs for others (e.g., `serper`, `duckduckgo`).
5. Ensure the resulting string output is appended to the fan-out aggregate (`fanout_outputs`) to merge gracefully with vector and sql results in the `synthesizer` and `reflect` nodes.

## 3. Configuration Contract

The expected `WebSearchDataSourceConfig` embedded within the graph's `data_sources` array:
- `type`: Must be `"web"`
- `binding`: Unique string identifier (used by LLM for source selection)
- `description`: Textual context provided to the LLM (e.g., "Use this to search the live internet for recent news.")
- `provider`: `"google" | "serper" | "duckduckgo"` (others are stubs)
- `max_results`: integer indicating how many links to synthesize.

## 4. Graph Adjustments (`retrieval_augmented.yaml`)

**Before:**
`web: web_search` condition routing static intent to static node.

**After:**
The `condition_map` within `builder.py` and the `retrieval_augmented.yaml` template continues mapping the `web` data source type to the `web_search` node via `Send`.
No edge changes are required, just removing the intent override.

