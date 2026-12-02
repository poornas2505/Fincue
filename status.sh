#!/bin/bash

# BeeWise Status Script
# Check status of all services

echo "🐝 BeeWise Status"
echo "=================="
echo ""

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/platform.sh
source "$ROOT/scripts/platform.sh"
cd "$ROOT"

BACKEND_PORT="${BEEWISE_BACKEND_PORT:-8000}"
FRONTEND_PORT="${BEEWISE_FRONTEND_PORT:-3000}"
ADMIN_PORT="${BEEWISE_ADMIN_PORT:-3001}"

# Check if a process is running
check_process() {
    local pidfile=$1
    local service_name=$2
    local port=$3
    
    if [ -f "$pidfile" ]; then
        local pid=$(cat "$pidfile")
        if ps -p $pid > /dev/null 2>&1; then
            echo -e "${GREEN}✓${NC} $service_name (PID: $pid, Port: $port)"
            return 0
        else
            echo -e "${RED}✗${NC} $service_name (stale PID file)"
            return 1
        fi
    else
        local listener=""
        if [ -n "$port" ]; then
            listener="$(listening_pids "$port" | head -1)"
        fi
        if [ -n "$listener" ]; then
            echo -e "${YELLOW}⚠${NC} $service_name (running on port $port, PID: $listener, no PID file)"
            return 0
        else
            echo -e "${RED}✗${NC} $service_name (not running)"
            return 1
        fi
    fi
}

report_data_services

echo ""
echo "BeeWise Services:"
check_process ".pids/backend.pid" "Backend API" "$BACKEND_PORT"
check_process ".pids/worker.pid" "Celery Worker" ""
check_process ".pids/frontend.pid" "Frontend" "$FRONTEND_PORT"
check_process ".pids/admin-frontend.pid" "Admin Frontend" "$ADMIN_PORT"

# Check for celery workers differently since they don't bind to a port
echo ""
if pgrep -f "celery.*app.worker" > /dev/null 2>&1; then
    echo -e "${GREEN}✓${NC} Celery processes running: $(pgrep -f "celery.*app.worker" | wc -l | xargs)"
else
    echo -e "${YELLOW}⚠${NC} No Celery worker processes found"
fi

echo ""
echo "URLs:"
if [ -n "$(listening_pids "$BACKEND_PORT")" ]; then
    echo -e "${GREEN}✓${NC} Backend:  http://localhost:${BACKEND_PORT}"
    echo -e "${GREEN}✓${NC} API Docs: http://localhost:${BACKEND_PORT}/docs"
else
    echo -e "${RED}✗${NC} Backend:  http://localhost:${BACKEND_PORT} (not accessible)"
fi

if [ -n "$(listening_pids "$FRONTEND_PORT")" ]; then
    echo -e "${GREEN}✓${NC} Frontend: http://localhost:${FRONTEND_PORT}"
else
    echo -e "${RED}✗${NC} Frontend: http://localhost:${FRONTEND_PORT} (not accessible)"
fi

if [ -n "$(listening_pids "$ADMIN_PORT")" ]; then
    echo -e "${GREEN}✓${NC} Admin:    http://localhost:${ADMIN_PORT}"
else
    echo -e "${RED}✗${NC} Admin:    http://localhost:${ADMIN_PORT} (not accessible)"
fi

echo ""

