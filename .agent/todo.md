## Current Task

SecureTool enforcement — COMPLETE. See `plans/router/high_secure_tool_enforcement.md`.

### Summary of Changes (this session)

#### Brain RLS (Layer 2: Database-level tenant isolation)
- [x] `_rls_policies()` — creates `brain_app` (RLS enforced) and `brain_admin` (BYPASSRLS) roles
- [x] RLS policies on 10 tables: knowledge_nodes, knowledge_edges, knowledge_aliases, episodic_events, user_facts, agent_traces, catalog_taxonomy, news_raw, news_facts, news_posts
- [x] `tenant_connection()` context manager in `PostgresStoreBase`
- [x] `set_tenant_context()` helper with fail-closed semantics
- [x] All store mixins migrated: traces, graph, episodes, search, taxonomy
- [x] Integrated into `ensure_schema()` startup flow

#### NSZU Permissions (Least-Privilege)
- [x] `tool:*` → `tool:execute_medical_sql` in `router_client.py` (both tokens)

#### Shield Fallback
- [x] Registration: stores secret locally when Shield unavailable
- [x] Stream auth: checks local secrets as fallback before fail-closed

#### mTLS
- [x] Plan created at `plans/infra/medium_mtls_grpc.md` (PLANNED, LOW risk)

### Remaining
- [ ] Deploy Router + Brain with new RLS policies
- [ ] Deploy NSZU with updated permissions
- [ ] mTLS implementation (separate plan, lower priority)
