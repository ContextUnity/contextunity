# ContextForge consolidation plan (moved)

**Authoritative plan:** [planner/plans/active/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md](../../../../planner/plans/active/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md)

Implementation docs for `services/forge/` live here; the executable checklist and phase linkage are maintained in planner.

## Security (WS-7 summary)

- **No local `mint_service_token`** in Forge/MCP — use Shield provisioning (`contextshield create-forge`) + bootstrap `IssueSessionToken`, same family as `create-view`.
- Unified MCP: auth on HTTP, subprocess tools stdio-only by default, separate process from ASGI.
- **WS-7a deliverables:** draft `contextshield create-forge` + `forge/auth/session.py` skeleton (see plan §WS-7a).
- **WS-8:** Brain Admin RPC (`ListTenants`, cross-tenant trace/analytics reads) — replaces View `brain_db` RLS bypass; `admin:read` on Brain interceptor.
- **WS-9 (deferred):** platform fail-closed bootstrap when `CU_PROJECT_SECRET` / Shield bootstrap missing.
- Full audit table and checklist: plan §9 and WS-7.
