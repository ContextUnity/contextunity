# ContextView — Full Documentation

**Control Plane and Dashboard Layer of ContextUnity**

ContextView provides operator-facing UI and monitoring surfaces for ContextUnity. It aggregates service health, execution telemetry, and read-side analytics through stable service contracts.

---

## Overview

Primary responsibilities:

1. **Dashboard Views** — health, execution, and service-level observability
2. **Admin Surface** — operational controls and configuration views
3. **Read-side Aggregation** — combines data from service APIs and caches
4. **Multi-instance Monitoring** — supports aggregated Brain views where configured

---

## Integration Model

- ContextView consumes service data via service APIs/contracts.
- Shared cache layers are used for low-latency dashboard reads.
- Cross-service integrations remain generic and project-agnostic.

---

## Migrated Service Notes (from retired `services/contextview/docs/`)

- Shield/Zero integration in View is intentionally contract-driven.
- No direct hard coupling is required in core View runtime.
- Project-specific UI behavior must remain in project repositories.

---

## Documentation Policy

- `contextview-fulldoc.md` is the canonical in-repo service reference.
- Public docs belong to `docs/view/` when active.
- Project-specific behavior belongs under `cu-projects/<project>/`.

---

*Last updated: February 2026*
