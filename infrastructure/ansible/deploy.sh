#!/usr/bin/env bash
# ContextUnity deployment helper
# Usage: ./deploy.sh <command> [options]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"


VAULT_ARGS=(--ask-vault-pass)

# ── Hosts ────────────────────────────────────────────────
ALL_APP_HOSTS="cu-brain,cu-router,cu-shield,cu-forge,cu-worker"

# ── Colors ───────────────────────────────────────────────
RED=$'\033[0;31m'
GREEN=$'\033[0;32m'
CYAN=$'\033[0;36m'
BOLD=$'\033[1m'
NC=$'\033[0m'

usage() {
    cat <<EOF
${BOLD}ContextUnity Deploy${NC}

${CYAN}Usage:${NC}
  ./deploy.sh <command> [hosts] [extra ansible args...]

${CYAN}Commands:${NC}
  ${GREEN}deploy${NC}  [hosts]      Sync code, reinstall locked dependencies, restart services
  ${GREEN}site${NC}    [hosts]      Full stack (OS packages + data + app + venv)
  ${GREEN}status${NC}  [hosts]      Show service status, ports, disk
  ${GREEN}logs${NC}    <host> [svc] Show journalctl logs (last 50 lines)
  ${GREEN}sync${NC}    [hosts]      Sync code only (no restart)
  ${GREEN}restart${NC} [hosts]      Restart services only (no sync)
  ${GREEN}help${NC}                 Show this help

${CYAN}Hosts:${NC}
  cu-brain, cu-router, cu-shield, cu-forge, cu-worker, cu-data, cu-infra
  Comma-separated for multiple: cu-router,cu-brain
  Omit to target all app hosts.

${CYAN}Examples:${NC}
  ./deploy.sh deploy cu-router                       # Deploy Router only
  ./deploy.sh deploy cu-router,cu-brain              # Deploy Router + Brain
  ./deploy.sh deploy                                 # Deploy all app hosts
  ./deploy.sh site cu-router                         # Full Router host deployment
  ./deploy.sh status                                 # Check all services
  ./deploy.sh logs cu-router                         # Router logs (all services)
  ./deploy.sh logs cu-router router                  # Router service logs only
  ./deploy.sh sync cu-router                         # Sync code without restart
  ./deploy.sh restart cu-router                      # Restart without syncing

${CYAN}CellEdge cutover:${NC}
  Read ../deployment.md#offline-celledge-cutover before any Stage run.
  Deploy/sync cu-brain first; run the one-shot database migration manually
  from cu-brain. Do not treat deploy or restart as a database migration.
EOF
}

cmd_deploy() {
    local hosts="${1:-$ALL_APP_HOSTS}"
    shift 2>/dev/null || true
    echo -e "${GREEN}▶ Deploying:${NC} ${BOLD}${hosts}${NC}"
    ansible-playbook playbooks/deploy.yml \
        --limit "$hosts" -b "${VAULT_ARGS[@]}" "$@"
}

cmd_site() {
    local hosts="${1:-all}"
    shift 2>/dev/null || true
    echo -e "${GREEN}▶ Full site deploy:${NC} ${BOLD}${hosts}${NC}"
    ansible-playbook playbooks/site.yml \
        --limit "$hosts" -b "${VAULT_ARGS[@]}" "$@"
}

cmd_status() {
    local hosts="${1:-all}"
    shift 2>/dev/null || true
    echo -e "${GREEN}▶ Status:${NC} ${BOLD}${hosts}${NC}"
    ansible-playbook playbooks/status.yml \
        --limit "$hosts" -b "${VAULT_ARGS[@]}" "$@"
}

cmd_logs() {
    local host="${1:?Usage: ./deploy.sh logs <host> [service]}"
    local svc="${2:-}"
    local unit=""
    if [[ -n "$svc" ]]; then
        unit="-u context${svc}"
    else
        # All context* units on that host
        unit="-u 'context*'"
    fi
    echo -e "${GREEN}▶ Logs:${NC} ${BOLD}${host}${NC} ${svc:-all services}"
    # shellcheck disable=SC2029
    ssh "$host" "sudo journalctl ${unit} -n 50 --no-pager -o short-iso"
}


cmd_sync() {
    local hosts="${1:-$ALL_APP_HOSTS}"
    shift 2>/dev/null || true
    echo -e "${GREEN}▶ Sync code only:${NC} ${BOLD}${hosts}${NC}"
    ansible-playbook playbooks/deploy.yml \
        --limit "$hosts" -b "${VAULT_ARGS[@]}" --tags sync "$@"
}

cmd_restart() {
    local hosts="${1:-$ALL_APP_HOSTS}"
    shift 2>/dev/null || true
    echo -e "${GREEN}▶ Restart services:${NC} ${BOLD}${hosts}${NC}"
    ansible "$hosts" -b -m shell \
        -a "systemctl restart context*.service" \
        "${VAULT_ARGS[@]}" "$@"
    # Show status after restart
    ansible "$hosts" -b -m command \
        -a 'systemctl list-units "context*" --no-pager' \
        "${VAULT_ARGS[@]}" "$@"
}

# ── Main ──────────────────────────────────────────────────
command="${1:-help}"
shift 2>/dev/null || true

case "$command" in
    deploy)  cmd_deploy "$@" ;;
    site)    cmd_site "$@" ;;
    status)  cmd_status "$@" ;;
    logs)    cmd_logs "$@" ;;
    sync)    cmd_sync "$@" ;;
    restart) cmd_restart "$@" ;;
    help|-h|--help) usage ;;
    *)
        echo -e "${RED}Unknown command:${NC} $command"
        usage
        exit 1
        ;;
esac
