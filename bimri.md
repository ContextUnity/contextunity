<!-- BIMRI v1.0 | Last Maintained: 2026-04-22 | Sessions: 5 | Token Est: ~200 -->
<!-- Maintenance Due: After 15 sessions or when token estimate exceeds 15,000 -->

# BIMRI: Memory File

## Tier 1: Core Intelligence
[IMPORTANCE:5] [TIMESTAMP:2026-04-20] [TAGS:purpose,core] [WEIGHT:5.0]
Workspace purpose: Platform for launching AI agents in production, service mesh Agentic AI. Creating a secure environment for safe operation.

[IMPORTANCE:5] [TIMESTAMP:2026-04-20] [TAGS:constraints,skills] [WEIGHT:5.0]
Mandatory rules: Always use skills /test_driven_development, /enforce_security_model, /Code Quality, /caveman, and /Platform Boundary.

[IMPORTANCE:5] [TIMESTAMP:2026-04-20] [TAGS:preferences,planning,docs,execution] [WEIGHT:5.0]
Workflow preference: Do not write plans for simple fixes. Only write plans when explicitly instructed ("write a plan"). If instructed to "execute" or move to the next task, execute immediately without blocking on a plan. Store complex plans in docs/plans/.

[IMPORTANCE:5] [TIMESTAMP:2026-04-20] [TAGS:git,commits,constraints] [WEIGHT:5.0]
Commit constraint: Always make commits ONLY after a direct instruction from the user. Even if permission to commit was granted previously, this permission applies to only one commit. Every subsequent commit requires a new explicit request/approval from the user.

## Tier 2: Active Context
<!-- Current work. Max ~8,000 tokens. Freshness decays per lookup table. -->
[IMPORTANCE:3] [TIMESTAMP:2026-04-20] [TAGS:security,dashboard,auth] [WEIGHT:3.0]
Applied security patch to require staff_member_required on all ContextView dashboard routes and added initial regression test outline.

[IMPORTANCE:4] [TIMESTAMP:2026-04-20] [TAGS:security,agui,idor] [WEIGHT:4.0]
Executed security fix for vuln-0003 (AG-UI IDOR closed by enforcing verify_session_ownership and claiming headless sessions in `/agui` endpoint). Created plan for MCP as instructed.

[IMPORTANCE:4] [TIMESTAMP:2026-04-20] [TAGS:security,pki,auth] [WEIGHT:4.0]
Executed security fix for vuln-0004 (Shield project admin policy escalation blocked in pki handler and policy db layer; enforced bounding issued session tokens to the bootstrap project).

[IMPORTANCE:2] [TIMESTAMP:2026-04-20] [TAGS:router,persistence,pydantic] [WEIGHT:2.0]
Clarified router loading error due to outdated ToolConfig schema vs Redis persistence for pinkpony and nszu projects.

[IMPORTANCE:3] [TIMESTAMP:2026-04-20] [TAGS:router,fix,payloads,redis] [WEIGHT:3.0]
Fixed ToolConfig schema to allow `bidi` and `commerce` types again, and implemented automatic deletion of invalid Redis registration payloads on failure during router startup.

[IMPORTANCE:4] [TIMESTAMP:2026-04-22] [TAGS:router,data-flow,auth,performance] [WEIGHT:4.0]
Fixed Router data flow leakage by enforcing SPOT final_output routing. Eliminated 2x latency via Redis public key caching. Resolved Brain trace auth by using 'platform' service identity for telemetry.

## Tier 3: Pattern Recognition
<!-- Derived insights. Max ~3,500 tokens. Confidence-scored. -->
