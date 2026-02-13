#!/bin/bash
# Start ContextUnity services
# 
# Architecture:
#   - services: Brain, Router, Worker (SHARED across all projects, start once)
#   - infrastructure: PostgreSQL, Redis, Temporal (can be project-specific or shared)
#
# Usage (run from repo root or infrastructure/scripts):
#   ./infrastructure/scripts/start_contextunity_services.sh services              # Start shared services (Brain, Router, Worker)
#   ./infrastructure/scripts/start_contextunity_services.sh infrastructure [project]  # Start infrastructure for project (default: traverse)
#   ./infrastructure/scripts/start_contextunity_services.sh all [project]         # Start services + infrastructure for project
#   ./infrastructure/scripts/start_contextunity_services.sh status                # Check status of all services
#
# Monorepo: services live under REPO_ROOT/services/<name>. Set PROJECTS_ROOT to project repos root (e.g. cu-projects) if not using REPO_ROOT/projects.

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Repo root: we are in infrastructure/scripts
CU_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
PROJECTS_ROOT="${PROJECTS_ROOT:-$HOME/Projects/cu-projects}"

# Load service-level env (infra-only: ports, DB URLs, Redis).
# Project-specific config (models, prompts) is passed via gRPC payload.
ENV_SERVICES="$CU_ROOT/infrastructure/.env.services"
if [ -f "$ENV_SERVICES" ]; then
    set -a
    source "$ENV_SERVICES"
    set +a
    echo -e "Loaded service env from $ENV_SERVICES"
fi

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Service to start (first arg)
SERVICE="${1:-all}"

# Project name (second arg, only used for infrastructure)
PROJECT="${2:-traverse}"
PROJECT_DIR="$PROJECTS_ROOT/$PROJECT"

echo -e "${BLUE}🚀 Starting ContextUnity Services${NC}"
echo "=================================="

# Start shared services (Brain, Router, Worker) - these are SHARED across all projects
# Optionally can start project-specific Brain instance (e.g., for nszu)
start_services() {
    local brain_project="${1:-}"  # Optional: project name for project-specific Brain
    
    if [ -n "$brain_project" ]; then
        echo -e "${BLUE}🔧 Starting services with project-specific Brain for: ${GREEN}$brain_project${NC}${BLUE}...${NC}"
        start_brain "$brain_project"
    else
        echo -e "${BLUE}🔧 Starting SHARED services (Brain, Router, Worker)...${NC}"
        echo "These services are shared across all projects and use tenant_id for isolation."
        echo ""
        start_brain
    fi
    
    start_router
    start_worker
}

# Start infrastructure (PostgreSQL, Redis, Temporal) - can be project-specific
start_infrastructure() {
    # Validate project exists if infrastructure is requested
    if [ ! -d "$PROJECT_DIR" ]; then
        echo -e "${YELLOW}⚠️  Project '$PROJECT' not found at $PROJECT_DIR${NC}"
        echo "Available projects (PROJECTS_ROOT=$PROJECTS_ROOT):"
        if [ -d "$PROJECTS_ROOT" ]; then
            ls -1 "$PROJECTS_ROOT" | grep -v __pycache__ | grep -v __init__ | sed 's/^/  - /'
        else
            echo "  (Set PROJECTS_ROOT to your projects root, e.g. path to cu-projects)"
        fi
        exit 1
    fi
    
    echo -e "${BLUE}📦 Starting infrastructure for project: ${GREEN}$PROJECT${NC}${BLUE}...${NC}"
    
    # Check if .env exists in project or create minimal one
    ENV_FILE="$PROJECT_DIR/.env"
    if [ ! -f "$ENV_FILE" ]; then
        echo -e "${YELLOW}⚠️  Warning: .env file not found at $ENV_FILE${NC}"
        echo "Creating minimal .env..."
        # Create project-specific .env with appropriate defaults
        if [ "$PROJECT" = "nszu_report_analyst" ]; then
            # NSZU uses its own database and can have its own Brain
            cat > "$ENV_FILE" <<EOF
# Minimal .env for ContextUnity services (project: $PROJECT)
DATABASE_URL=postgresql://nszu:nszu_local@localhost:5433/nszu
BRAIN_DATABASE_URL=postgresql://nszu:nszu_local@localhost:5433/nszu
BRAIN_PORT=50053
REDIS_URL=redis://localhost:6379/0
TEMPORAL_HOST=localhost:7233
ROUTER_PORT=50050
WORKER_PORT=50052
CONTEXT_BRAIN_URL=localhost:50053
CONTEXT_ROUTER_URL=localhost:50050
CONTEXT_WORKER_URL=localhost:50052
EOF
        elif [ "$PROJECT" = "pinkpony" ]; then
            # PinkPony uses its own PostgreSQL for Brain storage
            cat > "$ENV_FILE" <<EOF
# Minimal .env for ContextUnity services (project: $PROJECT)
DATABASE_URL=postgresql://brain:brain_dev@localhost:5433/brain
BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5433/brain
REDIS_URL=redis://localhost:6379/0
TEMPORAL_HOST=localhost:7233
BRAIN_PORT=50051
ROUTER_PORT=50050
WORKER_PORT=50052
CONTEXT_BRAIN_URL=localhost:50051
CONTEXT_ROUTER_URL=localhost:50050
CONTEXT_WORKER_URL=localhost:50052
EOF
        else
            # Default: shared infrastructure (traverse, etc.)
            cat > "$ENV_FILE" <<EOF
# Minimal .env for ContextUnity services (project: $PROJECT)
DATABASE_URL=postgresql://contextunity:contextunity@localhost:5432/contextunity
BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5432/contextunity
REDIS_URL=redis://localhost:6379/0
TEMPORAL_HOST=localhost:7233
BRAIN_PORT=50051
ROUTER_PORT=50050
WORKER_PORT=50052
CONTEXT_BRAIN_URL=localhost:50051
CONTEXT_ROUTER_URL=localhost:50050
CONTEXT_WORKER_URL=localhost:50052
EOF
        fi
        echo -e "${GREEN}✅ Created minimal .env file${NC}"
    fi

    
    # Check if project has docker-compose.yml
    if [ -f "$PROJECT_DIR/docker-compose.yml" ]; then
        echo "Using project's docker-compose.yml"
        cd "$PROJECT_DIR"
    elif [ -f "$PROJECTS_ROOT/traverse/docker-compose.yml" ]; then
        echo "Using traverse's docker-compose.yml (shared infrastructure)"
        cd "$PROJECTS_ROOT/traverse"
    else
        echo -e "${YELLOW}⚠️  No docker-compose.yml found. Skipping infrastructure startup.${NC}"
        echo "You may need to start PostgreSQL, Redis, and Temporal manually."
        return
    fi
    
    # Try to start common infrastructure services
    # Different projects may have different service names
    if docker compose ps 2>/dev/null | grep -qE "(temporal|redis|postgres|db)"; then
        echo -e "${GREEN}✅ Infrastructure already running${NC}"
    else
        # Try common service names
        if docker compose config 2>/dev/null | grep -q "temporal-db\|temporal:"; then
            docker compose up -d temporal-db redis temporal 2>/dev/null || \
            docker compose up -d postgres redis 2>/dev/null || \
            docker compose up -d db redis 2>/dev/null || \
            docker compose up -d 2>/dev/null
        elif docker compose config 2>/dev/null | grep -q "postgres:"; then
            docker compose up -d postgres redis 2>/dev/null || docker compose up -d 2>/dev/null
        elif docker compose config 2>/dev/null | grep -q "db:"; then
            docker compose up -d db redis 2>/dev/null || docker compose up -d 2>/dev/null
        else
            docker compose up -d 2>/dev/null || true
        fi
        
        if [ $? -eq 0 ]; then
            echo -e "${GREEN}✅ Infrastructure started${NC}"
            echo "Waiting for services to be ready..."
            sleep 5
        else
            echo -e "${YELLOW}⚠️  Could not start infrastructure. Check docker-compose.yml${NC}"
        fi
    fi
}

# Start Brain service
# If project is provided, uses project-specific database configuration
start_brain() {
    local brain_project="${1:-}"
    local brain_port="${BRAIN_PORT:-50051}"
    local log_file="/tmp/brain.log"
    local pid_file="/tmp/brain.pid"
    
    # For project-specific Brain (e.g., nszu), use different port and config.
    # All config comes from .env.services or pre-set env vars — no project .env sourced here.
    if [ -n "$brain_project" ] && [ "$brain_project" = "nszu_report_analyst" ]; then
        brain_port="${BRAIN_NSZU_PORT:-50053}"  # Different port for nszu Brain
        log_file="/tmp/brain-nszu.log"
        pid_file="/tmp/brain-nszu.pid"
        echo -e "${BLUE}🧠 Starting ContextBrain for NSZU (gRPC :$brain_port)...${NC}"
        export BRAIN_DATABASE_URL="${BRAIN_NSZU_DATABASE_URL:-postgresql://nszu:nszu_local@localhost:5433/nszu}"
        export BRAIN_INSTANCE_NAME="${BRAIN_NSZU_INSTANCE_NAME:-nszu}"
    else
        echo -e "${BLUE}🧠 Starting ContextBrain (gRPC :$brain_port)...${NC}"
        export BRAIN_DATABASE_URL="${BRAIN_DATABASE_URL:-postgresql://brain:brain_dev@localhost:5432/contextunity}"
        export BRAIN_INSTANCE_NAME="${BRAIN_INSTANCE_NAME:-shared}"
    fi
    
    cd "$CU_ROOT/services/contextbrain"
    
    # Check if already running
    if lsof -Pi :$brain_port -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${YELLOW}⚠️  Brain already running on :$brain_port${NC}"
        return
    fi
    
    # Set environment
    export BRAIN_PORT="$brain_port"
    export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"
    
    # Start in background
    uv run python -m contextbrain.service > "$log_file" 2>&1 &
    BRAIN_PID=$!
    echo $BRAIN_PID > "$pid_file"
    echo -e "${GREEN}✅ Brain started (PID: $BRAIN_PID, Port: $brain_port)${NC}"
    echo "   Database: $BRAIN_DATABASE_URL"
    echo "   Logs: tail -f $log_file"
    sleep 2
}

# Start Router service
start_router() {
    echo -e "${BLUE}🔄 Starting ContextRouter (gRPC :50050)...${NC}"
    cd "$CU_ROOT/services/contextrouter"
    
    # Check if already running
    if lsof -Pi :50050 -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${YELLOW}⚠️  Router already running on :50050${NC}"
        return
    fi
    
    # Set environment
    export ROUTER_PORT="${ROUTER_PORT:-50050}"
    export CONTEXT_BRAIN_URL="${CONTEXT_BRAIN_URL:-localhost:50051}"
    export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"
    
    # Start in background
    uv run contextrouter serve > /tmp/router.log 2>&1 &
    ROUTER_PID=$!
    echo $ROUTER_PID > /tmp/router.pid
    echo -e "${GREEN}✅ Router started (PID: $ROUTER_PID)${NC}"
    echo "   Logs: tail -f /tmp/router.log"
    sleep 2
}

# Start Worker service
start_worker() {
    echo -e "${BLUE}⚙️  Starting ContextWorker (gRPC :50052)...${NC}"
    cd "$CU_ROOT/services/contextworker"
    
    # Check if already running
    if lsof -Pi :50052 -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${YELLOW}⚠️  Worker already running on :50052${NC}"
        return
    fi
    
    # Set environment
    export WORKER_PORT="${WORKER_PORT:-50052}"
    export TEMPORAL_HOST="${TEMPORAL_HOST:-localhost:7233}"
    export CONTEXT_BRAIN_URL="${CONTEXT_BRAIN_URL:-localhost:50051}"
    export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"
    
    # Start gRPC server
    uv run python -m contextworker.service > /tmp/worker.log 2>&1 &
    WORKER_PID=$!
    echo $WORKER_PID > /tmp/worker.pid
    echo -e "${GREEN}✅ Worker gRPC started (PID: $WORKER_PID)${NC}"
    echo "   Logs: tail -f /tmp/worker.log"
    sleep 2
}

# Check service status
check_status() {
    echo ""
    echo -e "${BLUE}📊 Service Status:${NC}"
    echo "=================="
    
    if lsof -Pi :50051 -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${GREEN}✅ Brain:50051 - RUNNING${NC}"
    else
        echo -e "${YELLOW}❌ Brain:50051 - NOT RUNNING${NC}"
    fi
    
    if lsof -Pi :50050 -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${GREEN}✅ Router:50050 - RUNNING${NC}"
    else
        echo -e "${YELLOW}❌ Router:50050 - NOT RUNNING${NC}"
    fi
    
    if lsof -Pi :50052 -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${GREEN}✅ Worker:50052 - RUNNING${NC}"
    else
        echo -e "${YELLOW}❌ Worker:50052 - NOT RUNNING${NC}"
    fi
    
    # Check NSZU Brain (if running)
    if lsof -Pi :50053 -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${GREEN}✅ Brain (NSZU):50053 - RUNNING${NC}"
    fi
    
    # Check ContextView
    if lsof -Pi :8300 -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${GREEN}✅ ContextView:8300 - RUNNING${NC}"
    else
        echo -e "${YELLOW}❌ ContextView:8300 - NOT RUNNING${NC}"
    fi
    
    # Check Redis (may be in different projects)
    if lsof -Pi :6379 -sTCP:LISTEN -t >/dev/null 2>&1 || docker compose ps 2>/dev/null | grep -q "redis.*Up"; then
        echo -e "${GREEN}✅ Redis:6379 - RUNNING${NC}"
    else
        echo -e "${YELLOW}❌ Redis:6379 - NOT RUNNING${NC}"
    fi
    
    # Check Temporal (may be in different projects)
    if lsof -Pi :7233 -sTCP:LISTEN -t >/dev/null 2>&1 || docker compose ps 2>/dev/null | grep -q "temporal.*Up"; then
        echo -e "${GREEN}✅ Temporal:7233 - RUNNING${NC}"
    else
        echo -e "${YELLOW}❌ Temporal:7233 - NOT RUNNING${NC}"
    fi
}

# Start ContextView dashboard (optional, separate service)
start_view() {
    echo -e "${BLUE}📊 Starting ContextView Dashboard...${NC}"
    cd "$CU_ROOT/services/contextview"
    
    # Check if already running
    if lsof -Pi :8300 -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${YELLOW}⚠️  ContextView already running on :8300${NC}"
        return
    fi
    
    # ContextView reads its own config from settings.py + its own .env.
    # Service-level env already loaded from .env.services at script start.

    # Set defaults
    export DATABASE_URL="${DATABASE_URL:-postgresql://contextunity:contextunity@localhost:5432/contextunity}"
    export CONTEXT_BRAIN_URL="${CONTEXT_BRAIN_URL:-localhost:50051}"
    export CONTEXT_ROUTER_URL="${CONTEXT_ROUTER_URL:-localhost:50050}"
    export CONTEXT_WORKER_URL="${CONTEXT_WORKER_URL:-localhost:50052}"
    export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"
    
    # Run migrations if needed
    if [ ! -f "$CU_ROOT/services/contextview/.migrated" ]; then
        echo "Running migrations..."
        uv run python manage.py migrate --noinput 2>/dev/null || true
        touch "$CU_ROOT/services/contextview/.migrated"
    fi
    
    # Start in background
    uv run python manage.py runserver 0.0.0.0:8300 > /tmp/contextview.log 2>&1 &
    VIEW_PID=$!
    echo $VIEW_PID > /tmp/contextview.pid
    echo -e "${GREEN}✅ ContextView started (PID: $VIEW_PID, Port: 8300)${NC}"
    echo "   URL: http://localhost:8300"
    echo "   Logs: tail -f /tmp/contextview.log"
    sleep 2
}

# Main
case "$SERVICE" in
    services)
        # Start shared services (Brain, Router, Worker) - no project needed
        # Optional: can specify project for project-specific Brain
        start_services
        check_status
        ;;
    infrastructure|infra)
        # Start infrastructure for specific project
        start_infrastructure
        check_status
        ;;
    view)
        # Start ContextView dashboard
        start_view
        check_status
        ;;
    all)
        # Start shared services + infrastructure for project
        # For nszu, use project-specific Brain
        if [ "$PROJECT" = "nszu_report_analyst" ]; then
            start_services "$PROJECT"  # Pass project for nszu-specific Brain
        else
            start_services
        fi
        start_infrastructure
        # Optionally start ContextView with infrastructure (set START_VIEW=1)
        if [ -n "${START_VIEW:-}" ] && [ "$START_VIEW" != "0" ]; then
            start_view
        fi
        check_status
        ;;
    status)
        check_status
        ;;
    *)
        echo "Usage: $0 [services|infrastructure|view|all|status] [project]"
        echo ""
        echo "Commands:"
        echo "  services                    # Start SHARED services (Brain, Router, Worker) - one instance for all projects"
        echo "  infrastructure [project]    # Start infrastructure (PostgreSQL, Redis, Temporal) for project (default: traverse)"
        echo "  view                        # Start ContextView dashboard (monitoring UI)"
        echo "  all [project]               # Start services + infrastructure for project (default: traverse)"
        echo "  status                      # Check status of all services"
        echo ""
        echo "Examples:"
        echo "  $0 services                 # Start shared services (Brain, Router, Worker)"
        echo "  $0 infrastructure traverse  # Start infrastructure for traverse"
        echo "  $0 all traverse             # Start services + infrastructure for traverse"
        echo "  START_VIEW=1 $0 all        # Same + start ContextView (dashboard with infrastructure)"
        echo "  $0 all pinkpony             # Start services + infrastructure for pinkpony"
        echo "  $0 all nszu_report_analyst  # Start services + infrastructure for nszu (with project-specific Brain)"
        echo "  $0 view                     # Start ContextView dashboard only"
        echo ""
        echo "Architecture:"
        echo "  - services: Brain, Router, Worker are SHARED across all projects (start once)"
        echo "    Exception: nszu_report_analyst can have its own Brain instance (port 50053)"
        echo "  - infrastructure: PostgreSQL, Redis, Temporal can be project-specific or shared"
        echo "  - view: ContextView dashboard for monitoring (optional; run '\$0 view' or START_VIEW=1 with 'all')"
        echo ""
        echo "Brain Database Configuration:"
        echo "  - Shared Brain: BRAIN_DATABASE_URL from projects/traverse/.env (default: localhost:5432/contextunity)"
        echo "  - NSZU Brain: BRAIN_DATABASE_URL from projects/nszu_report_analyst/.env (default: localhost:5433/nszu)"
        echo ""
        echo "Available projects (PROJECTS_ROOT=$PROJECTS_ROOT):"
        if [ -d "$PROJECTS_ROOT" ]; then
            ls -1 "$PROJECTS_ROOT" | grep -v __pycache__ | grep -v __init__ | sed 's/^/  - /'
        else
            echo "  (Set PROJECTS_ROOT to your projects root, e.g. path to cu-projects)"
        fi
        exit 1
        ;;
esac

echo ""
echo -e "${GREEN}✅ Done!${NC}"
echo ""
echo "To stop services:"
echo "  kill \$(cat /tmp/brain.pid)        # Stop shared Brain"
[ -f /tmp/brain-nszu.pid ] && echo "  kill \$(cat /tmp/brain-nszu.pid)  # Stop NSZU Brain"
echo "  kill \$(cat /tmp/router.pid)       # Stop Router"
echo "  kill \$(cat /tmp/worker.pid)       # Stop Worker"
[ -f /tmp/contextview.pid ] && echo "  kill \$(cat /tmp/contextview.pid)  # Stop ContextView"
if [ -f "$PROJECT_DIR/docker-compose.yml" ]; then
    echo "  cd \$PROJECTS_ROOT/$PROJECT && docker compose down  # Stop infrastructure"
elif [ -f "$PROJECTS_ROOT/traverse/docker-compose.yml" ]; then
    echo "  cd \$PROJECTS_ROOT/traverse && docker compose down  # Stop shared infrastructure"
fi
