## Current Status

Documentation + project-agnostic audit — COMPLETE (2026-02-20).

### Done (this session)
- [x] Created `security_model` skill — Three-Layer security, permissions reference, NSZU compliance
- [x] Fixed `brain_connection` skill — correct BrainClient API (search/upsert, not query_memory/upsert_taxonomy)
- [x] Fixed docs/projects.md — tenant-specific permissions, tool:* → tool:{name}
- [x] Fixed docs/project-grpc-connect-boilerplate.md — stream_secret auth, Three-Layer registration
- [x] Fixed docs/security_architecture.md — SECURITY_ENFORCEMENT var, GAPs table, Master Plan links
- [x] Consolidated security plans — RAG docs superseded, mTLS marked Done, Master Plan updated
- [x] Project-agnostic audit:
  - contextrouter/matcher/data_loaders.py: tenant_id="traverse" default removed
  - contextview/seed_agents.py: NSZU agent hardcode removed
  - contextshield/env_store.py: nszu-specific docstring → generic
  - contextview/settings.py: nszu example → generic
  - contextview/views/agents.py: nszu example → generic
  - tests/test_contextunit_conformance.py: hardcoded NSZU path → env-driven CU_EXTERNAL_SCAN_DIRS
- [x] Fixed security_model/SKILL.md — permissions.py → permissions/ package (access.py, policy.py)
- [x] guard.py — documented bootstrap exception for os.environ usage

### Remaining (open tasks)
- [ ] Deploy Router + Brain with RLS policies (from previous session)
- [ ] GAP-2: ContextView admin_client.py — no token on Brain calls
- [ ] GAP-3: Router — no gRPC interceptor (only validate_dispatcher_access)
- [ ] GAP-4: Worker → Brain/Router — no token
- [ ] GAP-5: NSZU — no read-only DB user
- [ ] SECURITY_ENFORCEMENT: warn → enforce (after GAP-2..5 resolved)
- [ ] mTLS already deployed; update plan to Done status ✅ (already done)
