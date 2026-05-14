## Type Hardening Backlog (cortex)

- [ ] `brain.py`: `_BrainExtendedClient` Protocol incomplete — needs `search`, `get_recent_episodes`, `get_user_facts`, `add_episode`, `upsert` from SDK mixins. Build full `BrainClientProtocol`.
- [ ] `brain.py:56`: `access_token: object` → should be `ContextToken | None` (matches `BrainClientBase.__init__`)
- [ ] `contracts.py`: `PlatformResult` = `dict[str, object]` is same as `StateUpdate` in `cortex/types.py` — consider dedup
- [ ] `contracts.py`: `PlatformState` alias — rename to `ToolState` or drop entirely (just use `GraphState`)
- [ ] `sql_visualizer.py`: 27 errors — needs dedicated refactor (extract into typed class)
- [ ] `sql_planner.py` / `sql_executor.py` / `sql.py`: narrowing issues with dynamic state access + float() on None
- [ ] `builder.py`: LangGraph `StateGraph[BaseGraphState]` doesn't satisfy `TypedDictLikeV1` bound — investigate
- [ ] `dispatcher.py`: `RedisCheckpointSaver` assigned None
- [ ] `federated.py:90`: random `from typing import Any` inside function body
- [ ] `vertex_search.py` (Phase 3): Decouple RAG domain logic from storage I/O — extract `_parse_search_result` → `retrieval/rag/vertex_parser.py`, storage returns raw dicts, RAG pipeline converts to `RetrievedDoc`- [ ] Core Tests Refactoring (tracked in docs/plans/_system/high_refactor_tests.md)
- [ ] `permissions/constants.py`: Rename `GRAPH_MEDICAL` to a neutral name — it's project-scoped (NSZU) and doesn't belong in core constants.
