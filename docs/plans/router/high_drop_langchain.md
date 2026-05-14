## Task: Dropping LangChain-Core (Native SDK Migration)

**See also**: `docs/plans/router/high_router_graph_native_telemetry.md` — graph-native telemetry, `_token_usage` canonicalization, and replacing `BrainAutoTracer`’s LangChain callback dependency.

Date: 2026-04-12
Status: 📋 Planning
Complexity: Critical
Blast Radius: High (ContextRouter, Agents, Tools)
Scope: ContextRouter

### Context & Architecture
This task executes the phased removal of the `langchain-core` ecosystem and its provider packages (`langchain-anthropic`, `langchain-google-vertexai`, `langchain-community`), while **RETAINING** `langgraph` as the execution and state machine engine.

By implementing native LLM SDK interactions we gain direct access to latest features (Prompt Caching in Anthropic, Structured Outputs in OpenAI) without waiting for LangChain. We also achieve clean tracebacks and reduce transitive runtime "magic". Generation of `tool_calls` and parsing of streams will now be handled by our Fully Controlled Native Middleware layer, unifying Pydantic states and standard Python functions.

### Pre-flight Checks
- [ ] Read `services/router/AGENTS.md`
- [ ] Check `.agents/lessons.md` for LangGraph/LangChain quirks
- [ ] Identify affected test suites in `services/router/tests/`
- [ ] Assess structural regression risk across active agent graphs

### Execution Steps (Bite-Sized TDD)

#### Phase 1: Unification of Pydantic Schemas
**Files:**
- Create: `services/router/src/contextunity/router/cortex/messages.py`
- Modify: `services/router/src/contextunity/router/cortex/state.py`

- [ ] **Step 1: Write failing tests for native message schemas**
  ```python
  # services/router/tests/cortex/test_messages.py
  # test standardizing to CustomAIMessage and CustomHumanMessage without langchain_core imports
  ```
- [ ] **Step 2: Run test to verify it fails**
  Run: `uv run --package contextunity-router pytest services/router/tests/cortex/test_messages.py -v`
- [ ] **Step 3: Implement custom Pydantic schemas**
  ```python
  # Implement CustomHumanMessage, CustomAIMessage, CustomToolMessage inheriting strictly from pydantic.BaseModel
  ```
- [ ] **Step 4: Rewrite state reducers**
  ```python
  # Replace LangChain's 'add_messages' in state.py with native list appending/replacing logic
  ```
- [ ] **Step 5: Run linters and tests to verify**
  Run: `uv run ruff check services/router/src/`
  Run: `uv run --package contextunity-router pytest services/router/tests/cortex/test_messages.py -v`

#### Phase 2: Native Clients Implementation (LLM Wrappers)
**Files:**
- Modify: `services/router/src/contextunity/router/modules/models/llm/anthropic.py`
- Modify: `services/router/src/contextunity/router/modules/models/llm/openai.py`

- [ ] **Step 6: Implement native Anthropic SDK without langchain**
  ```python
  # Remove bind_tools and ChatAnthropic import. Use raw `anthropic` SDK client.
  ```
- [ ] **Step 7: Provide message converter**
  ```python
  # Write adapter mapping CustomHumanMessage -> [{"role": "user", "content": "..."}]
  ```
- [ ] **Step 8: Run tests for models**
  Run: `uv run --package contextunity-router pytest services/router/tests/models/ -v`

#### Phase 3: Tool Binding & Execution Pipeline
**Files:**
- Modify: `services/router/src/contextunity/router/service/tool_factory.py`
- Modify: `services/router/src/contextunity/router/cortex/nodes/execution.py`

- [ ] **Step 9: Abstract Tool JSON Schema Generator**
  ```python
  # Convert standard python callables or Federated tools to OpenAPI valid JSON schema dicts
  ```
- [ ] **Step 10: Implement direct ExecutionNode (Replace ToolNode)**
  ```python
  # langgraph.prebuilt.ToolNode expects langchain messages. We write an alternative dict-mapping executor.
  ```

#### Phase 4: Event Streaming Unification
**Files:**
- Modify: `services/router/src/contextunity/router/cortex/events.py`

- [ ] **Step 11: Normalizing stream events**
  ```python
  # Standardize TextDeltaEvent and ToolCallDeltaEvent emitted by native SDKs to map perfectly to current AGUI expectations, dropping langchain's astream_events structure.
  ```

#### Phase 5: Dependency Cleanup
- [ ] **Step 12: Remove packages**
  Run: `uv remove --package contextunity-router langchain-core langchain-anthropic langchain-google-vertexai langchain-community`
- [ ] **Step 13: Final monorepo verification**
  Run: `uv run pytest tests/`

### Risks & Mitigations
| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Loss of ToolNode compatibility | High | Critical | Develop a custom, lightweight `ExecutionNode` for dispatching native tool calls. |
| Streaming format regressions | Medium | High | Replicate the exact event stream payloads currently expected by the frontend UI. Add UI integration tests. |
| Malformed Tool JSON outputs | Low | Medium | Embed strict `json_repair` within our SDK wrappers to guarantee valid dict injection to the graph. |

### Completion Criteria
- [ ] All tests pass without any `langchain` references
- [ ] Linting clean
- [ ] Docker image size is visibly reduced
- [ ] User acknowledged summary
