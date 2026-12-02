#!/bin/bash

# BeeWise Startup Script
# Starts backend, worker, and frontend services.
# macOS with Homebrew: starts Postgres and Redis with brew.
# Linux, and any machine using Docker: starts them with docker compose,
# or uses Postgres and Redis that are already installed locally.
# See scripts/platform.sh.

set -e

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/platform.sh
source "$ROOT/scripts/platform.sh"

echo "🐝 Starting BeeWise..."
echo ""

BACKEND_PORT="${BEEWISE_BACKEND_PORT:-8000}"
FRONTEND_PORT="${BEEWISE_FRONTEND_PORT:-3000}"
ADMIN_PORT="${BEEWISE_ADMIN_PORT:-3001}"
# The app listens on this computer only. To reach it from other devices, set
# BEEWISE_HTTPS=1, which keeps the plain HTTP ports local and shares one HTTPS
# address. BEEWISE_HOST=0.0.0.0 still works but sends sign-in tokens and bank
# data over plain HTTP, so it is only for a network you fully trust.
if [ "${BEEWISE_HTTPS:-}" = "1" ]; then
    APP_HOST="127.0.0.1"
else
    APP_HOST="${BEEWISE_HOST:-127.0.0.1}"
fi
case "$APP_HOST" in
    127.*|localhost|::1) APP_HOST_IS_LOCAL=1 ;;
    *)
        APP_HOST_IS_LOCAL=0
        echo "${YELLOW}BEEWISE_HOST=${APP_HOST}: other devices on this network can reach BeeWise over plain HTTP.${NC}"
        echo "${YELLOW}Use BEEWISE_HTTPS=1 instead to share it over HTTPS.${NC}"
        ;;
esac

ensure_data_services

require_port_available "$BACKEND_PORT" "Backend"
require_port_available "$FRONTEND_PORT" "Frontend"
if [ -d "$ROOT/admin-frontend/node_modules" ]; then
    require_port_available "$ADMIN_PORT" "Admin frontend"
fi

if [ ! -f "$ROOT/backend/venv/bin/activate" ]; then
    echo "${RED}Backend virtualenv is missing.${NC}" >&2
    echo "From the backend directory: python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt" >&2
    exit 1
fi

if [ ! -d "$ROOT/frontend/node_modules" ]; then
    echo "${RED}Frontend dependencies are missing.${NC}" >&2
    echo "Run: cd frontend && npm install" >&2
    exit 1
fi

if [ "$BACKEND_PORT" != "8000" ]; then
    echo "${YELLOW}Backend port is ${BACKEND_PORT}. frontend/.env.local should set NEXT_PUBLIC_API_URL=http://localhost:${BACKEND_PORT}${NC}"
fi

mkdir -p "$ROOT/.pids" "$ROOT/logs"

echo ""
echo "${GREEN}Starting Backend API...${NC}"
(
    cd "$ROOT/backend"
    # shellcheck disable=SC1091
    source venv/bin/activate
    nohup uvicorn app.main:app --reload --host "$APP_HOST" --port "$BACKEND_PORT" > "$ROOT/logs/backend.log" 2>&1 &
    echo $! > "$ROOT/.pids/backend.pid"
)
echo "Backend PID: $(cat "$ROOT/.pids/backend.pid")"

echo ""
echo "${GREEN}Starting Celery Worker...${NC}"
(
    cd "$ROOT/backend"
    # shellcheck disable=SC1091
    source venv/bin/activate
    nohup celery -A app.worker worker --loglevel=info > "$ROOT/logs/worker.log" 2>&1 &
    echo $! > "$ROOT/.pids/worker.pid"
)
echo "Worker PID: $(cat "$ROOT/.pids/worker.pid")"

echo ""
echo "${GREEN}Starting Celery Beat...${NC}"
(
    cd "$ROOT/backend"
    # shellcheck disable=SC1091
    source venv/bin/activate
    nohup celery -A app.worker beat --loglevel=info > "$ROOT/logs/beat.log" 2>&1 &
    echo $! > "$ROOT/.pids/beat.pid"
)
echo "Beat PID: $(cat "$ROOT/.pids/beat.pid")"

echo ""
echo "${GREEN}Starting Consumer Frontend...${NC}"
(
    cd "$ROOT/frontend"
    if [ "$APP_HOST" != "0.0.0.0" ]; then
        nohup npm run dev -- -H "$APP_HOST" -p "$FRONTEND_PORT" > "$ROOT/logs/frontend.log" 2>&1 &
    elif [ "$FRONTEND_PORT" = "3000" ]; then
        nohup npm run dev > "$ROOT/logs/frontend.log" 2>&1 &
    else
        nohup npm run dev -- -p "$FRONTEND_PORT" > "$ROOT/logs/frontend.log" 2>&1 &
    fi
    echo $! > "$ROOT/.pids/frontend.pid"
)
echo "Frontend PID: $(cat "$ROOT/.pids/frontend.pid")"

echo ""
echo "${GREEN}Starting Admin Frontend...${NC}"
if [ -d "$ROOT/admin-frontend/node_modules" ]; then
    (
        cd "$ROOT/admin-frontend"
        if [ "$APP_HOST" != "0.0.0.0" ]; then
            nohup npm run dev -- -H "$APP_HOST" -p "$ADMIN_PORT" > "$ROOT/logs/admin-frontend.log" 2>&1 &
        elif [ "$ADMIN_PORT" = "3001" ]; then
            nohup npm run dev > "$ROOT/logs/admin-frontend.log" 2>&1 &
        else
            nohup npm run dev -- -p "$ADMIN_PORT" > "$ROOT/logs/admin-frontend.log" 2>&1 &
        fi
        echo $! > "$ROOT/.pids/admin-frontend.pid"
    )
    echo "Admin Frontend PID: $(cat "$ROOT/.pids/admin-frontend.pid")"
else
    echo "${YELLOW}Admin frontend not set up. Run 'cd admin-frontend && npm install' first.${NC}"
fi

HTTPS_PORT="${BEEWISE_HTTPS_PORT:-8443}"
if [ "${BEEWISE_HTTPS:-}" = "1" ]; then
    echo ""
    echo "${GREEN}Starting secure address for other computers...${NC}"
    "$ROOT/scripts/issue-lan-cert.sh"
    require_port_available "$HTTPS_PORT" "HTTPS"
    (
        cd "$ROOT"
        BEEWISE_CERT_DIR="$ROOT/.beewise-runtime/certs" \
        BEEWISE_HTTPS_PORT="$HTTPS_PORT" \
        BEEWISE_FRONTEND_PORT="$FRONTEND_PORT" \
        BEEWISE_BACKEND_PORT="$BACKEND_PORT" \
        nohup node scripts/lan-https-proxy.js > "$ROOT/logs/https.log" 2>&1 &
        echo $! > "$ROOT/.pids/https.pid"
    )
    echo "HTTPS PID: $(cat "$ROOT/.pids/https.pid")"
fi

echo ""
echo "${GREEN}✅ BeeWise is starting up!${NC}"
echo ""
echo "📊 URLs:"
echo "  Consumer Frontend: http://localhost:${FRONTEND_PORT}"
echo "  Admin Frontend:    http://localhost:${ADMIN_PORT}"
echo "  Backend:           http://localhost:${BACKEND_PORT}"
echo "  API Docs:          http://localhost:${BACKEND_PORT}/docs"
if command -v ip >/dev/null 2>&1; then
    LAN_IP="$(ip -4 -br addr show scope global 2>/dev/null | awk '{print $3}' | cut -d/ -f1 | head -1)"
    if [ -n "$LAN_IP" ] && { [ "${BEEWISE_HTTPS:-}" = "1" ] || [ "$APP_HOST_IS_LOCAL" = "0" ]; }; then
        echo ""
        echo "  Other computers on this network:"
        if [ "${BEEWISE_HTTPS:-}" = "1" ]; then
            echo "    https://${LAN_IP}:${HTTPS_PORT}"
        else
            echo "    App:   http://${LAN_IP}:${FRONTEND_PORT}"
            echo "    Admin: http://${LAN_IP}:${ADMIN_PORT}"
        fi
    fi
fi
echo ""
echo "📝 Logs:"
echo "  Backend:        tail -f logs/backend.log"
echo "  Worker:         tail -f logs/worker.log"
echo "  Beat:           tail -f logs/beat.log"
echo "  Frontend:       tail -f logs/frontend.log"
echo "  Admin Frontend: tail -f logs/admin-frontend.log"
echo ""
echo "🛑 To stop all services, run: ./stop.sh"
echo ""
