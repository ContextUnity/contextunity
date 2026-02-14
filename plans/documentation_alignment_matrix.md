# documentation alignment matrix

updated: 2026-02-13
status: in progress
canonical execution plan: `plans/execution_master_plan.md`

## scope

Track alignment for each service across:

1. docs site (`docs/<service>/`)
2. service fulldoc (`services/<service>/<service>-fulldoc.md`)
3. service agent guide (`services/<service>/AGENTS.md`)
4. shared skills/workflows (`.agents/`)

## matrix

| service | docs site | service fulldoc | agents | skills linkage | notes |
|---|---|---|---|---|---|
| contextcore | partial | partial | updated | partial | token docs need gRPC/HTTP parity note |
| contextbrain | partial | partial | updated | partial | handler-level token enforcement docs pending |
| contextrouter | partial | partial | updated | partial | dispatcher boundary docs must match runtime |
| contextworker | partial | minimal | updated | partial | sub-agent execution docs pending |
| contextcommerce | partial | partial | updated | partial | gRPC/direct-db status should be explicit |
| contextview | partial | partial | updated | partial | architecture notes need cleanup |
| contextshield | planned | minimal | updated | planned | early stage |
| contextzero | planned | minimal | updated | planned | early stage |
| contextspatial | planned | minimal | updated | planned | early stage |
| unity (cross-cutting) | N/A | N/A | N/A | N/A | health checks, K8s readiness, graceful shutdown |
| contextworkshop | planned/partial | partial | updated | partial | workshop/studio naming alignment pending |

## acceptance

- no stale path references (`scripts/`, `deploy/`) in active docs
- no contradictory status claims for same feature
- each service has aligned docs ownership + `AGENTS.md`
- each service plan folder uses `readme.md` and optional `done/` for completed plans
