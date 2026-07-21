# ContextUnity agent plugins

Uniform layout (one level — same as planner mempalace and root review-runner):

```text
.agents/plugins/
├── marketplace.json
└── <plugin-name>/
    ├── plugin.json
    ├── skills/…
    └── …
```

There is **no** nested `plugins/`. Hosts resolve packages by the explicit
path in `marketplace.json` or `.pi/settings.json` (`packages` / `extensions` /
`skills`).

| Package | Path |
|---|---|
| contextunity-dev (skills + local governed-workflow adapters) | `contextunity/.agents/plugins/contextunity-dev` |
| pi-governed-workflow (generic engine) | `../plugins/pi-governed-workflow` |
| pi-review-agents | `../plugins/pi-review-agents` |
| mempalace | `../planner/.agents/plugins/mempalace` |
