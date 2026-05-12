# CLI Local AutoReload
**Initiative**: packages/cli
**Priority**: High
**Status**: ✅ Completed

## 1. Context & Goal
Додати режим `--reload` до `contextunity up`, який автоматично перезапускає gRPC сервіси при зміні Python файлів у вихідному коді. Це пришвидшить розробку: замість ручного рестарту після кожної зміни — сервіс сам підхоплює зміни.

**Rationale & Impact**:
- Dev experience: зміни в `router/brain` підхоплюються автоматично
- Коли змінюється `packages/core` — перезапускаються **всі** сервіси (бо вони залежать від core)
- shield, zero, spatial, workshop — не входять в local supervisor, не моніторимо
- CLI називається `contextunity` (не `cu`)

## 2. Boundaries & Invariants
- **CLI package only**: зміни тільки в `packages/cli/`
- **Backward compatible**: `contextunity up` без `--reload` працює як раніше
- **Service modules watched**:
  - `services/brain/src/`
  - `services/router/src/`
  - `services/view/src/` (Django)
  - `services/worker/src/`
- **Core package triggers full restart**: `packages/core/src/` → restart all
- **Excluded**: shield, zero, spatial, workshop, commerce, rag

## 3. Execution Steps

### Phase 1: File Watcher Utility ✅
- [x] Створити `packages/cli/src/contextunity/cli/_watcher.py`
- [x] Використати `watchfiles` бібліотеку
- [x] Експортувати простий `watch(paths, callback)` API
- [x] Додати debounce (500ms) для запобігання multiple restarts при batch saves

### Phase 2: Modify LocalSupervisor ✅
- [x] Додати параметр `reload: bool = False` до `LocalSupervisor.__init__()`
- [x] Додати метод `_run_with_reload()`:
  - Запустити gRPC сервіси як **subprocess** (не в тому ж процесі)
  - Запустити file watcher
  - При зміні → kill subprocess → restart
- [x] Розрізняти зміни:
  - `packages/core/` → restart all (router, brain, view, worker)
  - `services/brain/` → restart brain only
  - `services/router/` → restart router only
  - `services/view/` → restart view only
  - `services/worker/` → restart worker only

### Phase 3: CLI Integration ✅
- [x] Додати `--reload` прапорець до `up()` команди в `main.py`
- [x] Передати `reload=True` до `LocalSupervisor`
- [x] Оновити help text: "Auto-reload on code changes (dev mode)"
- [x] Додати `-h` аліас для `--help` в Typer (вже є за замовчуванням)

### Phase 4: Testing
- [x] Перевірити `contextunity up --reload` запускає всі сервіси
- [x] Змінити файл у `services/router/` — переконатись що router рестартує
- [x] Змінити файл у `packages/core/` — переконатись що всі рестартують
- [x] Змінити файл у `services/shield/` — переконатись що нічого не рестартує

### Phase 5: Documentation
- [x] Оновити `packages/cli/README.md` з новою опцією
- [x] Додати секцію до `AGENTS.md` про dev workflow

### Phase 6: Config UX + External Services Hardening ✅
- [x] `config init` prompts for overwrite (`Y/n`) per file + `--yes` non-interactive mode
- [x] Added external `shield`/`zero` config sections (`enabled` + `url`) for local runtime injection
- [x] Startup/status now print external service reachability probes
- [x] Crash diagnostics show reason hints (port in use / last log line) in TUI
- [x] Secret-safe CLI/TUI output: endpoint credential redaction + masked security values by default

## 4. Files Changed

### Created
- `packages/cli/src/contextunity/cli/_watcher.py` — File watcher utility

### Modified
- `packages/cli/src/contextunity/cli/local_supervisor.py` — Added reload mode
- `packages/cli/src/contextunity/cli/main.py` — Added `--reload` flag
- `packages/cli/pyproject.toml` — Added `watchfiles` dependency

## 5. Usage

```bash
# Standard mode (no reload)
contextunity up

# Dev mode with auto-reload
contextunity up --reload
contextunity up -r  # short form

# Help
contextunity up --help
contextunity up -h  # alias
```

## 6. Notes

- gRPC сервіси запускаються як subprocess в reload mode
- Django View завжди запускається як subprocess
- При зміні `packages/core/` — всі сервіси рестартують
- При зміні конкретного сервісу — рестартує тільки він