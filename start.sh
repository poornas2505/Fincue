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

# BEEWISE_PROD=1 runs without the development servers: the API without
# auto-reload, and both frontends as optimized builds (next build, next start).
# Use it whenever anyone other than you can reach the app.
if [ "${BEEWISE_PROD:-}" = "1" ]; then
    UVICORN_RELOAD=()
    NEXT_MODE="start"
else
    UVICORN_RELOAD=(--reload)
    NEXT_MODE="dev"
fi

detect_lan_ip() {
    if command -v ip >/dev/null 2>&1; then
        ip -4 -br addr show scope global 2>/dev/null | awk '{print $3}' | cut -d/ -f1 | head -1
    elif command -v ipconfig >/dev/null 2>&1; then
        ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true
    elif command -v hostname >/dev/null 2>&1; then
        hostname -I 2>/dev/null | awk '{print $1}' || true
    fi
}

# The API only answers browsers at addresses it has been told about, and each
# page may only call addresses its content policy names. For plain-HTTP sharing
# (BEEWISE_HOST), name this computer's network address for both. HTTPS sharing
# needs neither, because the page and the API share one address.
if [ "$APP_HOST_IS_LOCAL" = "0" ]; then
    SHARE_IP="$(detect_lan_ip)"
    if [ -n "$SHARE_IP" ]; then
        export BEEWISE_LAN_ORIGINS="http://${SHARE_IP}:${FRONTEND_PORT},http://${SHARE_IP}:${ADMIN_PORT}"
        export BEEWISE_CSP_CONNECT="http://${SHARE_IP}:${BACKEND_PORT}"
    else
        echo "${YELLOW}Could not find this computer's network address. Set ALLOWED_ORIGINS in backend/.env${NC}"
        echo "${YELLOW}to the address other devices use, for example http://192.168.1.20:${FRONTEND_PORT}.${NC}"
    fi
fi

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
    nohup uvicorn app.main:app "${UVICORN_RELOAD[@]}" --host "$APP_HOST" --port "$BACKEND_PORT" > "$ROOT/logs/backend.log" 2>&1 &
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
    if [ "$NEXT_MODE" = "start" ]; then
        echo "Building the frontend (this takes a minute)..."
        npm run build > "$ROOT/logs/frontend-build.log" 2>&1 || {
            echo "${RED}Frontend build failed. See logs/frontend-build.log${NC}" >&2
            exit 1
        }
    fi
    if [ "$APP_HOST" != "0.0.0.0" ]; then
        nohup npm run "$NEXT_MODE" -- -H "$APP_HOST" -p "$FRONTEND_PORT" > "$ROOT/logs/frontend.log" 2>&1 &
    elif [ "$FRONTEND_PORT" = "3000" ]; then
        nohup npm run "$NEXT_MODE" > "$ROOT/logs/frontend.log" 2>&1 &
    else
        nohup npm run "$NEXT_MODE" -- -p "$FRONTEND_PORT" > "$ROOT/logs/frontend.log" 2>&1 &
    fi
    echo $! > "$ROOT/.pids/frontend.pid"
)
echo "Frontend PID: $(cat "$ROOT/.pids/frontend.pid")"

echo ""
echo "${GREEN}Starting Admin Frontend...${NC}"
if [ -d "$ROOT/admin-frontend/node_modules" ]; then
    (
        cd "$ROOT/admin-frontend"
        if [ "$NEXT_MODE" = "start" ]; then
            echo "Building the admin frontend..."
            npm run build > "$ROOT/logs/admin-frontend-build.log" 2>&1 || {
                echo "${RED}Admin frontend build failed. See logs/admin-frontend-build.log${NC}" >&2
                exit 1
            }
        fi
        if [ "$APP_HOST" != "0.0.0.0" ]; then
            nohup npm run "$NEXT_MODE" -- -H "$APP_HOST" -p "$ADMIN_PORT" > "$ROOT/logs/admin-frontend.log" 2>&1 &
        elif [ "$ADMIN_PORT" = "3001" ]; then
            nohup npm run "$NEXT_MODE" > "$ROOT/logs/admin-frontend.log" 2>&1 &
        else
            nohup npm run "$NEXT_MODE" -- -p "$ADMIN_PORT" > "$ROOT/logs/admin-frontend.log" 2>&1 &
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
