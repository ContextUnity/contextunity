# ContextUnity Documentation Index

Quick reference for finding documentation. Updated: March 2026.

## Entry Points

| Need | Where |
|------|-------|
| **Project integration** | [docs/projects.md](projects.md) — manifest-driven bootstrap |
| **Architecture** | [docs/architecture.md](architecture.md) |
| **Deployment** | [docs/deployment.md](deployment.md) |
| **Website (live)** | [docs/website/](website/) — Astro Starlight, docs.contextunity.com |

## By Topic

### Project Integration
- `docs/projects.md` — Full guide: manifest, bootstrap, patterns
- `docs/website/.../projects/` — Quick start on website
- `.agent/skills/new_project/SKILL.md` — Step-by-step scaffold

### Security
- `docs/website/.../core/security.md` — Per-project signing (HMAC/Shield)
- `docs/website/.../core/security-scope.md` — Scope and isolation
- `.agent/skills/security_model/SKILL.md` — Agent security reference
- `plans/security_asymmetric_isolation.plan.md` — Implementation plan

### SDK & Bootstrap
- `docs/website/.../core/sdk.md` — SDK overview
- `services/contextcore/src/contextcore/sdk/bootstrap.py` — `bootstrap_django` / `bootstrap_standalone`
- `services/contextcore/src/contextcore/sdk/config.py` — `ProjectBootstrapConfig`

### Manifest
- `services/contextcore/src/contextcore/manifest/models.py` — Schema
- `services/contextcore/src/contextcore/manifest/examples/` — Golden examples

## Plans

- `plans/readme.md` — Plans overview
- `plans/unified_project_manifest_66253c21.plan.md` — Project contract
- `plans/security_asymmetric_isolation.plan.md` — Per-project signing
- `plans/access_authorization_unification.plan.md` — Authorization model

## Service Fulldocs

- `services/contextcore/contextcore-fulldoc.md`
- `services/contextbrain/contextbrain-fulldoc.md`
- `services/contextrouter/contextrouter-fulldoc.md`
- (etc. — one per service)
