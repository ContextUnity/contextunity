# unity plans

Cross-cutting plans that affect **all services** (infrastructure, deployment, observability, analytics).

## active

- `high_contextdocs_mcp_server.md` — Workshop MCP: doc search (Brain vectors), smart ingestion, staleness detection, devtools (ruff/pytest). Lives in contextworkshop
- `mid_health_checks_kubernetes.md` — gRPC health checks, Django healthz endpoints, graceful shutdown, Docker Compose healthchecks, K8s probes for all 7 services
- `high_enterprise_analytics_platform.md` — enterprise analytics dashboards, usage patterns, BI

## done

No completed plans yet.

## policy

- Plans here affect the entire service mesh, not a single service
- Implementation typically starts in contextcore (shared SDK) then fans out
- Every plan must list per-service actions
