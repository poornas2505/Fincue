# Shared helpers for BeeWise dev scripts.
# Sourced by start.sh, stop.sh, and status.sh. Not executed directly.
#
# macOS with Homebrew keeps using brew services (existing Mac setup).
# Every other case prefers Docker Compose, which is the same on macOS and Linux.
# Force a mode with BEEWISE_SERVICES=brew|docker|native
# Optional local overrides live in .beewise.env (gitignored):
#   BEEWISE_SERVICES=docker
#   BEEWISE_BACKEND_PORT=8000
#   BEEWISE_FRONTEND_PORT=3000
#   BEEWISE_ADMIN_PORT=3001

if [ -z "${BEEWISE_ROOT:-}" ]; then
    BEEWISE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fi

if [ -f "$BEEWISE_ROOT/.beewise.env" ]; then
    set -a
    # shellcheck disable=SC1091
    . "$BEEWISE_ROOT/.beewise.env"
    set +a
fi

: "${BLUE:=$'\033[0;34m'}"
: "${GREEN:=$'\033[0;32m'}"
: "${YELLOW:=$'\033[1;33m'}"
: "${RED:=$'\033[0;31m'}"
: "${NC:=$'\033[0m'}"

beewise_service_mode() {
    if [ -n "${BEEWISE_SERVICES:-}" ]; then
        printf '%s\n' "$BEEWISE_SERVICES"
        return 0
    fi
    # Leave existing Mac setups on Homebrew even if Docker is also installed.
    if [ "$(uname -s)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
        printf '%s\n' "brew"
        return 0
    fi
    if docker info >/dev/null 2>&1 && { docker compose version >/dev/null 2>&1 || command -v docker-compose >/dev/null 2>&1; }; then
        printf '%s\n' "docker"
        return 0
    fi
    printf '%s\n' "native"
}

compose() {
    if docker compose version >/dev/null 2>&1; then
        (cd "$BEEWISE_ROOT" && docker compose "$@")
    elif command -v docker-compose >/dev/null 2>&1; then
        (cd "$BEEWISE_ROOT" && docker-compose "$@")
    else
        echo "Docker Compose is not installed." >&2
        return 127
    fi
}

ensure_data_services() {
    local mode
    mode="$(beewise_service_mode)"
    echo "${BLUE}Checking Postgres and Redis (${mode})...${NC}"
    case "$mode" in
        brew) ensure_brew_services ;;
        docker) ensure_docker_services ;;
        native) ensure_native_services ;;
        *)
            echo "Unknown BEEWISE_SERVICES=$mode. Use brew, docker, or native." >&2
            return 1
            ;;
    esac
}

ensure_brew_services() {
    if ! brew services list | grep -q "postgresql@14.*started"; then
        echo "${YELLOW}Starting PostgreSQL...${NC}"
        brew services start postgresql@14
    fi
    if ! brew services list | grep -q "redis.*started"; then
        echo "${YELLOW}Starting Redis...${NC}"
        brew services start redis
    fi
}

ensure_docker_services() {
    echo "${YELLOW}Starting PostgreSQL and Redis with Docker Compose...${NC}"
    compose up -d
    local i
    for i in $(seq 1 30); do
        if compose exec -T postgres pg_isready -U beewise -d beewise >/dev/null 2>&1 \
            && compose exec -T redis redis-cli ping 2>/dev/null | grep -q PONG; then
            warn_docker_database_url
            return 0
        fi
        sleep 1
    done
    echo "Postgres or Redis did not become ready. Check: docker compose ps" >&2
    return 1
}

warn_docker_database_url() {
    local env_file="$BEEWISE_ROOT/backend/.env"
    if [ -f "$env_file" ] && grep -Eq '^DATABASE_URL=postgresql://localhost/beewise[[:space:]]*$' "$env_file"; then
        echo "${YELLOW}Docker Postgres uses a password. In backend/.env set:${NC}"
        echo "  DATABASE_URL=postgresql://beewise:beewise@localhost:5432/beewise"
    fi
}

use_local_runtime() {
    local bin="$BEEWISE_ROOT/.beewise-runtime/bin"
    local lib="$BEEWISE_ROOT/.beewise-runtime/lib"
    if [ -d "$bin" ]; then
        case ":$PATH:" in
            *":$bin:"*) ;;
            *) export PATH="$bin:$PATH" ;;
        esac
    fi
    if [ -d "$lib" ]; then
        case ":${LD_LIBRARY_PATH:-}:" in
            *":$lib:"*) ;;
            *) export LD_LIBRARY_PATH="$lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" ;;
        esac
    fi
}

postgres_ready() {
    use_local_runtime
    if command -v pg_isready >/dev/null 2>&1; then
        pg_isready -q
        return $?
    fi
    if command -v ss >/dev/null 2>&1 && ss -ltn | grep -q ':5432 '; then
        return 0
    fi
    return 1
}

redis_ready() {
    use_local_runtime
    if command -v redis-cli >/dev/null 2>&1; then
        redis-cli ping 2>/dev/null | grep -q PONG
        return $?
    fi
    if command -v ss >/dev/null 2>&1 && ss -ltn | grep -q ':6379 '; then
        return 0
    fi
    return 1
}

try_systemctl_start() {
    local unit="$1"
    if ! command -v systemctl >/dev/null 2>&1; then
        return 1
    fi
    systemctl start "$unit" >/dev/null 2>&1 && return 0
    sudo -n systemctl start "$unit" >/dev/null 2>&1 && return 0
    return 1
}

ensure_native_services() {
    use_local_runtime
    local runtime="$BEEWISE_ROOT/.beewise-runtime"
    local pgdata="$runtime/pgdata"
    if ! postgres_ready; then
        if [ -x "$runtime/bin/pg_ctl" ] && [ -d "$pgdata" ]; then
            echo "${YELLOW}Starting local PostgreSQL...${NC}"
            pg_ctl -D "$pgdata" -l "$runtime/postgres.log" start
        else
            echo "${YELLOW}Starting PostgreSQL...${NC}"
            try_systemctl_start postgresql || try_systemctl_start postgresql@14 || true
        fi
    fi
    if ! redis_ready; then
        if [ -x "$runtime/bin/redis-server" ]; then
            echo "${YELLOW}Starting local Redis...${NC}"
            redis-server --daemonize yes --bind 127.0.0.1 --port 6379 \
                --dir "$runtime" --dbfilename dump.rdb \
                --pidfile "$runtime/redis.pid" --logfile "$runtime/redis.log"
        else
            echo "${YELLOW}Starting Redis...${NC}"
            try_systemctl_start redis-server || try_systemctl_start redis || true
        fi
    fi
    if ! postgres_ready || ! redis_ready; then
        echo "${RED}PostgreSQL and Redis need to be running.${NC}" >&2
        echo "Install them with your package manager, or install Docker and run: make docker-up" >&2
        echo "Docker uses the same commands on macOS and Linux. Then set:" >&2
        echo "  DATABASE_URL=postgresql://beewise:beewise@localhost:5432/beewise" >&2
        return 1
    fi
}

report_data_services() {
    local mode
    mode="$(beewise_service_mode)"
    echo "Postgres and Redis (${mode}):"
    case "$mode" in
        brew)
            if brew services list | grep -q "postgresql@14.*started"; then
                echo -e "${GREEN}✓${NC} PostgreSQL"
            else
                echo -e "${RED}✗${NC} PostgreSQL"
            fi
            if brew services list | grep -q "redis.*started"; then
                echo -e "${GREEN}✓${NC} Redis"
            else
                echo -e "${RED}✗${NC} Redis"
            fi
            ;;
        docker|native)
            if postgres_ready || { [ "$mode" = "docker" ] && compose exec -T postgres pg_isready -U beewise -d beewise >/dev/null 2>&1; }; then
                echo -e "${GREEN}✓${NC} PostgreSQL"
            else
                echo -e "${RED}✗${NC} PostgreSQL"
            fi
            if redis_ready || { [ "$mode" = "docker" ] && compose exec -T redis redis-cli ping 2>/dev/null | grep -q PONG; }; then
                echo -e "${GREEN}✓${NC} Redis"
            else
                echo -e "${RED}✗${NC} Redis"
            fi
            ;;
        *)
            echo -e "${RED}✗${NC} Unknown BEEWISE_SERVICES=$mode"
            ;;
    esac
}

listening_pids() {
    local port="$1"
    if [ -z "$port" ]; then
        return 0
    fi
    # macOS keeps using lsof. Linux ss can see listeners without extra privileges.
    if [ "$(uname -s)" = "Darwin" ] && command -v lsof >/dev/null 2>&1; then
        lsof -nP -iTCP:"$port" -sTCP:LISTEN -t 2>/dev/null || true
        return 0
    fi
    if command -v ss >/dev/null 2>&1; then
        ss -ltnpH "sport = :${port}" 2>/dev/null | sed -n 's/.*pid=\([0-9][0-9]*\).*/\1/p' | sort -u
        return 0
    fi
    if command -v lsof >/dev/null 2>&1; then
        lsof -nP -iTCP:"$port" -sTCP:LISTEN -t 2>/dev/null || true
    fi
}

pid_is_beewise() {
    local pid="$1"
    local args cwd
    args="$(ps -p "$pid" -o args= 2>/dev/null || true)"
    case "$args" in
        *app.main:app*|*app.worker*)
            return 0
            ;;
    esac
    cwd=""
    if [ -r "/proc/${pid}/cwd" ]; then
        cwd="$(readlink "/proc/${pid}/cwd" 2>/dev/null || true)"
    elif command -v lsof >/dev/null 2>&1; then
        cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
    fi
    case "$cwd" in
        "$BEEWISE_ROOT"|"$BEEWISE_ROOT"/*)
            return 0
            ;;
    esac
    return 1
}

port_blocked_by_other() {
    local port="$1"
    local pid
    for pid in $(listening_pids "$port"); do
        if ! pid_is_beewise "$pid"; then
            return 0
        fi
    done
    return 1
}

require_port_available() {
    local port="$1"
    local name="$2"
    local pid
    pid="$(listening_pids "$port" | head -1)"
    if [ -z "$pid" ]; then
        return 0
    fi
    if port_blocked_by_other "$port"; then
        echo "${RED}${name} port ${port} is already used by another program (PID ${pid}).${NC}" >&2
        echo "Leave that program running. Set a different port in .beewise.env, for example:" >&2
        echo "  BEEWISE_BACKEND_PORT=8002" >&2
        echo "and point frontend/.env.local at http://localhost:8002" >&2
        return 1
    fi
    echo "${YELLOW}${name} already looks like it is running on port ${port}. Run ./stop.sh first.${NC}" >&2
    return 1
}

stop_beewise_on_port() {
    local port="$1"
    local pid
    for pid in $(listening_pids "$port"); do
        if pid_is_beewise "$pid"; then
            kill "$pid" 2>/dev/null || true
            sleep 1
            if ps -p "$pid" >/dev/null 2>&1; then
                kill -9 "$pid" 2>/dev/null || true
            fi
        fi
    done
}
