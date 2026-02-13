#!/bin/bash
# Project-specific startup script template
# 
# This script provides functions for:
#   1. Checking if infrastructure is running
#   2. Starting local instances of Brain/Router/Worker OR connecting to shared services
#   3. Service addresses are configured via environment variables from .env
#
# Usage in project's start.sh:
#   source "$CU_ROOT/scripts/project_start_template.sh"
#   # Set PROJECT_NAME, PROJECT_DIR, CU_ROOT, SERVICE
#   # Load .env and set service addresses
#   main "$@"

set -e

# Check if infrastructure is running
check_infrastructure() {
    echo -e "${BLUE}🔍 Checking infrastructure...${NC}"
    
    local missing=0
    
    # Check PostgreSQL
    if echo "$DATABASE_URL" | grep -q "localhost"; then
        local db_host=$(echo "$DATABASE_URL" | sed -n 's/.*@\([^:]*\):.*/\1/p')
        local db_port=$(echo "$DATABASE_URL" | sed -n 's/.*:\([0-9]*\)\/.*/\1/p' || echo "5432")
        
        if ! nc -z "${db_host:-localhost}" "${db_port:-5432}" 2>/dev/null; then
            echo -e "${YELLOW}⚠️  PostgreSQL not accessible at ${db_host:-localhost}:${db_port:-5432}${NC}"
            missing=$((missing + 1))
        else
            echo -e "${GREEN}✅ PostgreSQL: ${db_host:-localhost}:${db_port:-5432}${NC}"
        fi
    fi
    
    # Check Redis
    local redis_host=$(echo "$REDIS_URL" | sed -n 's/.*:\/\/\([^:]*\):.*/\1/p' || echo "localhost")
    local redis_port=$(echo "$REDIS_URL" | sed -n 's/.*:\([0-9]*\)\/.*/\1/p' || echo "6379")
    
    if ! nc -z "${redis_host:-localhost}" "${redis_port:-6379}" 2>/dev/null; then
        echo -e "${YELLOW}⚠️  Redis not accessible at ${redis_host:-localhost}:${redis_port:-6379}${NC}"
        missing=$((missing + 1))
    else
        echo -e "${GREEN}✅ Redis: ${redis_host:-localhost}:${redis_port:-6379}${NC}"
    fi
    
    # Check Temporal
    local temporal_host=$(echo "$TEMPORAL_HOST" | cut -d: -f1)
    local temporal_port=$(echo "$TEMPORAL_HOST" | cut -d: -f2 || echo "7233")
    
    if ! nc -z "${temporal_host:-localhost}" "${temporal_port:-7233}" 2>/dev/null; then
        echo -e "${YELLOW}⚠️  Temporal not accessible at ${TEMPORAL_HOST}${NC}"
        missing=$((missing + 1))
    else
        echo -e "${GREEN}✅ Temporal: ${TEMPORAL_HOST}${NC}"
    fi
    
    if [ $missing -gt 0 ]; then
        echo ""
        echo -e "${YELLOW}⚠️  Some infrastructure services are not running.${NC}"
        echo "Start infrastructure with: ./start.sh infrastructure"
        return 1
    fi
    
    return 0
}

# Start infrastructure (PostgreSQL, Redis, Temporal)
start_infrastructure() {
    echo -e "${BLUE}📦 Starting infrastructure...${NC}"
    
    # Check if project has docker-compose.yml
    if [ -f "$PROJECT_DIR/docker-compose.yml" ]; then
        cd "$PROJECT_DIR"
        
        # Check if already running
        if docker compose ps 2>/dev/null | grep -qE "(temporal|redis|postgres|db).*Up"; then
            echo -e "${GREEN}✅ Infrastructure already running${NC}"
            return
        fi
        
        # Try to start services
        docker compose up -d 2>/dev/null || {
            echo -e "${YELLOW}⚠️  Could not start infrastructure. Check docker-compose.yml${NC}"
            return 1
        }
        
        echo -e "${GREEN}✅ Infrastructure started${NC}"
        echo "Waiting for services to be ready..."
        sleep 5
    else
        echo -e "${YELLOW}⚠️  No docker-compose.yml found in project${NC}"
        echo "Infrastructure must be started manually or via shared script"
        return 1
    fi
}

# Start Brain service (local instance)
start_brain() {
    local brain_port="${BRAIN_PORT}"
    local log_file="/tmp/brain-${PROJECT_NAME}.log"
    local pid_file="/tmp/brain-${PROJECT_NAME}.pid"
    
    echo -e "${BLUE}🧠 Starting ContextBrain (gRPC :$brain_port)...${NC}"
    cd "$CU_ROOT/services/contextbrain"
    
    # Check if already running
    if lsof -Pi :$brain_port -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${YELLOW}⚠️  Brain already running on :$brain_port${NC}"
        return
    fi
    
    # Set environment
    export BRAIN_DATABASE_URL
    export BRAIN_PORT="$brain_port"
    export REDIS_URL
    
    # Start in background
    uv run python -m contextbrain.service > "$log_file" 2>&1 &
    BRAIN_PID=$!
    echo $BRAIN_PID > "$pid_file"
    echo -e "${GREEN}✅ Brain started (PID: $BRAIN_PID, Port: $brain_port)${NC}"
    echo "   Database: $BRAIN_DATABASE_URL"
    echo "   Logs: tail -f $log_file"
    sleep 2
}

# Start Router service (local instance)
start_router() {
    local router_port="${ROUTER_PORT}"
    local log_file="/tmp/router-${PROJECT_NAME}.log"
    local pid_file="/tmp/router-${PROJECT_NAME}.pid"
    
    echo -e "${BLUE}🔄 Starting ContextRouter (gRPC :$router_port)...${NC}"
    cd "$CU_ROOT/services/contextrouter"
    
    # Check if already running
    if lsof -Pi :$router_port -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${YELLOW}⚠️  Router already running on :$router_port${NC}"
        return
    fi
    
    # Set environment
    export ROUTER_PORT="$router_port"
    export CONTEXT_BRAIN_URL="$BRAIN_URL"
    export REDIS_URL
    
    # Start in background
    uv run contextrouter serve > "$log_file" 2>&1 &
    ROUTER_PID=$!
    echo $ROUTER_PID > "$pid_file"
    echo -e "${GREEN}✅ Router started (PID: $ROUTER_PID, Port: $router_port)${NC}"
    echo "   Brain: $BRAIN_URL"
    echo "   Logs: tail -f $log_file"
    sleep 2
}

# Start Worker service (local instance)
start_worker() {
    local worker_port="${WORKER_PORT}"
    local log_file="/tmp/worker-${PROJECT_NAME}.log"
    local pid_file="/tmp/worker-${PROJECT_NAME}.pid"
    
    echo -e "${BLUE}⚙️  Starting ContextWorker (gRPC :$worker_port)...${NC}"
    cd "$CU_ROOT/services/contextworker"
    
    # Check if already running
    if lsof -Pi :$worker_port -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${YELLOW}⚠️  Worker already running on :$worker_port${NC}"
        return
    fi
    
    # Set environment
    export WORKER_PORT="$worker_port"
    export TEMPORAL_HOST
    export CONTEXT_BRAIN_URL="$BRAIN_URL"
    export REDIS_URL
    
    # Start in background
    uv run python -m contextworker.service > "$log_file" 2>&1 &
    WORKER_PID=$!
    echo $WORKER_PID > "$pid_file"
    echo -e "${GREEN}✅ Worker started (PID: $WORKER_PID, Port: $worker_port)${NC}"
    echo "   Temporal: $TEMPORAL_HOST"
    echo "   Brain: $BRAIN_URL"
    echo "   Logs: tail -f $log_file"
    sleep 2
}

# Check service status
check_status() {
    echo ""
    echo -e "${BLUE}📊 Service Status:${NC}"
    echo "=================="
    
    # Check if using local or shared services
    local brain_port=$(echo "$BRAIN_URL" | cut -d: -f2 || echo "50051")
    local router_port=$(echo "$ROUTER_URL" | cut -d: -f2 || echo "50050")
    local worker_port=$(echo "$WORKER_URL" | cut -d: -f2 || echo "50052")
    
    if lsof -Pi :$brain_port -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${GREEN}✅ Brain:$brain_port - RUNNING${NC}"
    else
        echo -e "${YELLOW}❌ Brain:$brain_port - NOT RUNNING${NC}"
    fi
    
    if lsof -Pi :$router_port -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${GREEN}✅ Router:$router_port - RUNNING${NC}"
    else
        echo -e "${YELLOW}❌ Router:$router_port - NOT RUNNING${NC}"
    fi
    
    if lsof -Pi :$worker_port -sTCP:LISTEN -t >/dev/null 2>&1; then
        echo -e "${GREEN}✅ Worker:$worker_port - RUNNING${NC}"
    else
        echo -e "${YELLOW}❌ Worker:$worker_port - NOT RUNNING${NC}"
    fi
    
    # Check infrastructure
    check_infrastructure > /dev/null 2>&1 || true
}

# Main function
main() {
    local SERVICE="${1:-all}"
    
    case "$SERVICE" in
        infrastructure|infra)
            start_infrastructure
            check_status
            ;;
        brain)
            check_infrastructure || exit 1
            start_brain
            check_status
            ;;
        router)
            check_infrastructure || exit 1
            start_router
            check_status
            ;;
        worker)
            check_infrastructure || exit 1
            start_worker
            check_status
            ;;
        all)
            start_infrastructure || echo -e "${YELLOW}⚠️  Infrastructure check failed, continuing...${NC}"
            
            # Check if START_LOCAL_SERVICES is set to start own instances
            if [ "${START_LOCAL_SERVICES:-false}" = "true" ]; then
                echo -e "${BLUE}🔧 Starting local service instances...${NC}"
                start_brain
                start_router
                start_worker
            else
                echo -e "${BLUE}🔗 Using shared services:${NC}"
                echo "   Brain: $BRAIN_URL"
                echo "   Router: $ROUTER_URL"
                echo "   Worker: $WORKER_URL"
                echo ""
                echo "To start local instances, set START_LOCAL_SERVICES=true in .env"
            fi
            
            check_status
            ;;
        status)
            check_status
            ;;
        *)
            echo "Usage: $0 [infrastructure|brain|router|worker|all|status]"
            echo ""
            echo "Commands:"
            echo "  infrastructure    # Start infrastructure (PostgreSQL, Redis, Temporal)"
            echo "  brain            # Start local Brain instance"
            echo "  router           # Start local Router instance"
            echo "  worker           # Start local Worker instance"
            echo "  all              # Start infrastructure + services (local if START_LOCAL_SERVICES=true)"
            echo "  status           # Check status of all services"
            echo ""
            echo "Configuration (via .env):"
            echo "  START_LOCAL_SERVICES=true    # Start own instances instead of using shared"
            echo "  CONTEXT_BRAIN_URL=...        # Brain address (default: localhost:50051)"
            echo "  CONTEXT_ROUTER_URL=...       # Router address (default: localhost:50050)"
            echo "  CONTEXT_WORKER_URL=...       # Worker address (default: localhost:50052)"
            echo "  BRAIN_PORT=...               # Port for local Brain (default: 50051)"
            echo "  ROUTER_PORT=...              # Port for local Router (default: 50050)"
            echo "  WORKER_PORT=...              # Port for local Worker (default: 50052)"
            exit 1
            ;;
    esac
    
    echo ""
    echo -e "${GREEN}✅ Done!${NC}"
    echo ""
    echo "To stop services:"
    [ -f "/tmp/brain-${PROJECT_NAME}.pid" ] && echo "  kill \$(cat /tmp/brain-${PROJECT_NAME}.pid)    # Stop Brain"
    [ -f "/tmp/router-${PROJECT_NAME}.pid" ] && echo "  kill \$(cat /tmp/router-${PROJECT_NAME}.pid)   # Stop Router"
    [ -f "/tmp/worker-${PROJECT_NAME}.pid" ] && echo "  kill \$(cat /tmp/worker-${PROJECT_NAME}.pid)   # Stop Worker"
    if [ -f "$PROJECT_DIR/docker-compose.yml" ]; then
        echo "  cd $PROJECT_DIR && docker compose down  # Stop infrastructure"
    fi
}
