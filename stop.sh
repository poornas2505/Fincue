#!/bin/bash

# BeeWise Stop Script
# Stops all running services

echo "🛑 Stopping BeeWise..."

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/platform.sh
source "$ROOT/scripts/platform.sh"
cd "$ROOT"

BACKEND_PORT="${BEEWISE_BACKEND_PORT:-8000}"
FRONTEND_PORT="${BEEWISE_FRONTEND_PORT:-3000}"
ADMIN_PORT="${BEEWISE_ADMIN_PORT:-3001}"
HTTPS_PORT="${BEEWISE_HTTPS_PORT:-8443}"

# Function to kill process and its children
kill_process() {
    local pidfile=$1
    local service_name=$2
    
    if [ -f "$pidfile" ]; then
        local pid=$(cat "$pidfile")
        if ps -p $pid > /dev/null 2>&1; then
            echo "${RED}Stopping ${service_name}...${NC}"
            # Kill the process and all its children
            pkill -P $pid 2>/dev/null || true
            kill $pid 2>/dev/null || true
            sleep 1
            # Force kill if still running
            if ps -p $pid > /dev/null 2>&1; then
                kill -9 $pid 2>/dev/null || true
            fi
            echo "✓ ${service_name} stopped"
        else
            echo "✓ ${service_name} not running"
        fi
        rm -f "$pidfile"
    else
        echo "✓ ${service_name} not running (no PID file)"
    fi
}

# Stop services
if [ "${BEEWISE_HTTPS:-}" = "1" ]; then
    kill_process ".pids/https.pid" "HTTPS"
fi
kill_process ".pids/frontend.pid" "Frontend"
kill_process ".pids/admin-frontend.pid" "Admin Frontend"
kill_process ".pids/worker.pid" "Worker"
kill_process ".pids/beat.pid" "Beat"
kill_process ".pids/backend.pid" "Backend"

# Stop BeeWise listeners that outlived their PID files.
# Other programs on these ports are left alone.
echo ""
echo "Cleaning up remaining BeeWise processes..."
stop_beewise_on_port "$BACKEND_PORT"
stop_beewise_on_port "$FRONTEND_PORT"
stop_beewise_on_port "$ADMIN_PORT"
if [ "${BEEWISE_HTTPS:-}" = "1" ]; then
    stop_beewise_on_port "$HTTPS_PORT"
fi

# Kill any celery workers and beat started for this app
pkill -f "celery.*app.worker" 2>/dev/null || true

echo ""
echo "${GREEN}✅ All services stopped${NC}"

