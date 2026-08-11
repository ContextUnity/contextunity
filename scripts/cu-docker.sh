#!/bin/bash
# ContextUnity Docker Compose Management Script
# ============================================================
# Usage:
#   ./scripts/cu-docker.sh start        # Start all services
#   ./scripts/cu-docker.sh stop        # Stop all
#   ./scripts/cu-docker.sh restart     # Restart all
#   ./scripts/cu-docker.sh status       # Show status
#   ./scripts/cu-docker.sh logs <svc>   # Show logs for service
#   ./scripts/cu-docker.sh ps          # Show containers
#   ./scripts/cu-docker.sh build       # Rebuild images

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CU_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COMPOSE_FILE="$CU_ROOT/docker-compose.yml"
ENV_FILE="$CU_ROOT/.env"
DOCUMENT_WRITER_SERVICES=(forge-jobs forge-mcp forge brain)
DOCUMENT_CUTOVER_SERVICES=(brain-migrate worker forge-jobs forge-mcp forge brain)

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

# Load env if exists
if [ -f "$ENV_FILE" ]; then
    set -a
    source "$ENV_FILE"
    set +a
fi

cd "$CU_ROOT"

show_help() {
    echo "ContextUnity Docker Compose Manager"
    echo ""
    echo "Usage: ./scripts/cu-docker.sh <command> [service]"
    echo ""
    echo "Commands:"
    echo "  start     Start all or specific service(s)"
    echo "  stop      Stop all services"
    echo "  restart   Restart all or specific service(s)"
    echo "  status    Show service status"
    echo "  logs      Show logs (optional: service name)"
    echo "  ps        Show running containers"
    echo "  build     Rebuild service images"
    echo "  clean     Remove containers and volumes"
    echo ""
    echo "Examples:"
    echo "  ./scripts/cu-docker.sh start          # Start all"
    echo "  ./scripts/cu-docker.sh start brain    # Start brain only"
    echo "  ./scripts/cu-docker.sh logs router   # Tail router logs"
    echo "  ./scripts/cu-docker.sh clean         # Full reset"
}

requires_document_cutover() {
    local requested_service="$1"
    local cutover_service
    for cutover_service in "${DOCUMENT_CUTOVER_SERVICES[@]}"; do
        if [ "$requested_service" = "$cutover_service" ]; then
            return 0
        fi
    done
    return 1
}

quiesce_document_writers() {
    echo -e "${YELLOW}🛑 Quiescing canonical document writers before cutover...${NC}"
    docker compose -f "$COMPOSE_FILE" stop "${DOCUMENT_WRITER_SERVICES[@]}"
    local running_writers
    running_writers="$(
        docker compose -f "$COMPOSE_FILE" ps \
            --status running \
            --services \
            "${DOCUMENT_WRITER_SERVICES[@]}"
    )"
    if [ -n "$running_writers" ]; then
        echo -e "${RED}Canonical document writers remain active; refusing cutover:${NC}" >&2
        echo "$running_writers" >&2
        return 1
    fi
}

cmd_start() {
    local service="${1:-}"
    if [ -z "$service" ] || requires_document_cutover "$service"; then
        quiesce_document_writers
    fi
    if [ -n "$service" ]; then
        echo -e "${BLUE}🚀 Starting ${service}...${NC}"
        docker compose -f "$COMPOSE_FILE" up -d "$service"
    else
        echo -e "${BLUE}🚀 Starting all services...${NC}"
        docker compose -f "$COMPOSE_FILE" up -d
    fi
    echo -e "${GREEN}✅ Services started${NC}"
    docker compose -f "$COMPOSE_FILE" ps
}

cmd_stop() {
    echo -e "${YELLOW}🛑 Stopping all services...${NC}"
    docker compose -f "$COMPOSE_FILE" stop
    echo -e "${GREEN}✅ Services stopped${NC}"
}

cmd_restart() {
    cmd_stop
    cmd_start "$@"
}

cmd_status() {
    echo -e "${BLUE}📊 Service Status${NC}"
    echo "=================================="
    docker compose -f "$COMPOSE_FILE" ps
    echo ""
    echo "Ports:"
    docker compose -f "$COMPOSE_FILE" ps --format json 2>/dev/null | jq -r '.[] | "\(.Service): \(.Ports // "n/a")"' 2>/dev/null || true
}

cmd_logs() {
    local service="${1:-}"
    if [ -n "$service" ]; then
        docker compose -f "$COMPOSE_FILE" logs -f "$service"
    else
        echo -e "${YELLOW}⚠️  Please specify a service: ./scripts/cu-docker.sh logs <service>${NC}"
        exit 1
    fi
}

cmd_ps() {
    docker compose -f "$COMPOSE_FILE" ps
}

cmd_build() {
    echo -e "${BLUE}🔨 Building service images...${NC}"
    docker compose -f "$COMPOSE_FILE" build
    echo -e "${GREEN}✅ Build complete${NC}"
}

cmd_clean() {
    echo -e "${RED}⚠️  This will remove ALL containers and volumes!${NC}"
    read -p "Are you sure? [y/N] " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        docker compose -f "$COMPOSE_FILE" down -v --remove-orphans
        echo -e "${GREEN}✅ Clean complete${NC}"
    else
        echo "Cancelled."
    fi
}

# Main
COMMAND="${1:-}"
shift || true

case "$COMMAND" in
    start|stop|restart|status|logs|ps|build|clean)
        cmd_"$COMMAND" "$@"
        ;;
    help|--help|-h|"")
        show_help
        ;;
    *)
        echo -e "${RED}Unknown command: $COMMAND${NC}"
        show_help
        exit 1
        ;;
esac
