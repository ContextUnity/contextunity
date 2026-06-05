# ContextUnity dev typing (`types/`)

Dev-only pyright assets (baselines, third-party stubs, guard scripts). **Not runtime packages** — unlike `packages/core` or `packages/cli`.

| Path | Purpose |
|------|---------|
| [`django/`](django/) | Strict basedpyright baseline + Django ecosystem stubs — **[README](django/README.md)** (wiring, test tiers, when to update) |

Host apps keep runtime Protocols and domain TypedDicts in-project (`commerce.typing`, `view.typing`, `dashboard.typing`, …).
