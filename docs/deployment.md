# contextunity deployment

updated: 2026-02-13
status: active

## recommended startup path

Use infrastructure scripts from:

- `infrastructure/scripts/start_contextunity_services.sh`

Common commands:

- `./infrastructure/scripts/start_contextunity_services.sh services`
- `./infrastructure/scripts/start_contextunity_services.sh infrastructure <project>`
- `./infrastructure/scripts/start_contextunity_services.sh all <project>`
- `./infrastructure/scripts/start_contextunity_services.sh status`

## standard local endpoints

- `CONTEXT_BRAIN_URL=localhost:50051`
- `CONTEXT_ROUTER_URL=localhost:50050`
- `CONTEXT_WORKER_URL=localhost:50052`

## notes

- services must read env/config through their own config entrypoints
- project `.env` is sourced by infrastructure scripts, not by service modules directly
- ContextView is optional and runs separately

## references

- architecture: `docs/architecture.md`
- projects configuration: `docs/projects.md`
- execution plan: `plans/execution_master_plan.md`
