#!/usr/bin/env bash

set -Eeuo pipefail

APP_NAME="Trading Noobs"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
HOST="${HOST:-0.0.0.0}"
RUN_BACKEND=1
RUN_FRONTEND=1
RUN_MARKET_WORKER=1
INSTALL_MODE="auto"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$SCRIPT_DIR/backend"
FRONTEND_DIR="$SCRIPT_DIR/frontend"
BACKEND_VENV="$BACKEND_DIR/venv"
if [[ "${1:-}" == "--personal" ]]; then
    shift
    exec "$BACKEND_VENV/bin/python" -u "$SCRIPT_DIR/scripts/personal_journal.py" "$@"
fi
PYTHON_CMD=""
SERVICE_NAMES=()
SERVICE_PIDS=()

RED=$'\033[0;31m'
GREEN=$'\033[0;32m'
YELLOW=$'\033[1;33m'
CYAN=$'\033[0;36m'
WHITE=$'\033[1;37m'
NC=$'\033[0m'

usage() {
    cat <<USAGE
$APP_NAME local startup

Usage:
  ./start.sh [options]

Options:
  --personal           Use the private local journal (see --personal --help).
  --backend-only       Start only the FastAPI backend.
  --frontend-only      Start only the Next.js frontend.
  --no-market-worker   Do not start the local market-data job worker.
  --skip-install       Do not install missing dependencies.
  --install            Install dependencies even if they already exist.
  --backend-port PORT  Backend port. Default: $BACKEND_PORT
  --frontend-port PORT Frontend port. Default: $FRONTEND_PORT
  --host HOST          Backend bind host. Default: $HOST
  -h, --help           Show this help.

Examples:
  ./start.sh
  ./start.sh --skip-install
  ./start.sh --backend-only --backend-port 8001
USAGE
}

log() {
    printf '%s\n' "${CYAN}[$(date '+%H:%M:%S')]${NC} $*"
}

ok() {
    printf '%s\n' "${GREEN}[OK]${NC} $*"
}

warn() {
    printf '%s\n' "${YELLOW}[WARN]${NC} $*"
}

die() {
    printf '%s\n' "${RED}[ERROR]${NC} $*" >&2
    exit 1
}

need_command() {
    command -v "$1" >/dev/null 2>&1 || die "$1 is required but was not found."
}

version_at_least() {
    local version="${1##* }"
    version="${version#v}"
    local required_major="${2:-0}"
    local required_minor="${3:-0}"
    local major minor

    IFS=. read -r major minor _ <<<"$version"
    major="${major:-0}"
    minor="${minor:-0}"
    [[ "$major" =~ ^[0-9]+$ ]] || return 1
    [[ "$minor" =~ ^[0-9]+$ ]] || minor=0
    ((major > required_major || (major == required_major && minor >= required_minor)))
}

check_python() {
    if command -v python3 >/dev/null 2>&1; then
        PYTHON_CMD="python3"
    elif command -v python >/dev/null 2>&1; then
        PYTHON_CMD="python"
    else
        die "Python 3.10+ is required."
    fi

    local version
    version="$($PYTHON_CMD --version 2>&1)"
    if ! version_at_least "$version" 3 10; then
        die "Python 3.10+ is required. Found: $version"
    fi
    ok "Python found: $version"
}

check_node() {
    need_command node
    need_command npm

    local version
    version="$(node --version 2>&1)"
    if version_at_least "$version" 20; then
        ok "Node.js found: $version"
    else
        warn "Node.js 20+ is recommended for this frontend. Found: $version"
    fi
}

ensure_backend_env() {
    local env_file="$BACKEND_DIR/.env"
    local example_file="$BACKEND_DIR/.env.example"

    [[ -f "$env_file" ]] && return

    if [[ -f "$example_file" ]]; then
        cp "$example_file" "$env_file"
        ok "Created backend/.env from .env.example"
        return
    fi

    cat >"$env_file" <<'EOF'
DATABASE_URL=sqlite:///./tradingnoobs.db
SECRET_KEY=dev-secret-key-change-in-production
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
EOF
    ok "Created backend/.env with local defaults"
}

backend_requirements() {
    if [[ -f "$BACKEND_DIR/requirements-dev.txt" ]]; then
        printf '%s\n' "$BACKEND_DIR/requirements-dev.txt"
    else
        printf '%s\n' "$BACKEND_DIR/requirements.txt"
    fi
}

needs_install() {
    local marker="$1"
    shift

    [[ "$INSTALL_MODE" == "force" ]] && return 0
    [[ "$INSTALL_MODE" == "auto" ]] || return 1
    [[ ! -f "$marker" ]] && return 0

    local requirement_file
    for requirement_file in "$@"; do
        [[ -f "$requirement_file" && "$requirement_file" -nt "$marker" ]] && return 0
    done
    return 1
}

setup_backend() {
    check_python
    ensure_backend_env

    local requirements_file
    requirements_file="$(backend_requirements)"
    local dependency_marker="$BACKEND_VENV/.deps_installed"

    if [[ ! -d "$BACKEND_VENV" ]]; then
        [[ "$INSTALL_MODE" != "skip" ]] || die "Backend virtual environment is missing. Run ./start.sh or create backend/venv manually."
        log "Creating backend virtual environment..."
        (cd "$BACKEND_DIR" && "$PYTHON_CMD" -m venv venv)
    fi

    if needs_install "$dependency_marker" "$requirements_file" "$BACKEND_DIR/requirements.txt"; then
        log "Installing backend dependencies..."
        "$BACKEND_VENV/bin/python" -m pip install --upgrade pip >/dev/null
        "$BACKEND_VENV/bin/python" -m pip install -r "$requirements_file"
        date '+%Y-%m-%d %H:%M:%S' >"$dependency_marker"
    else
        ok "Backend dependencies already prepared"
    fi
}

setup_frontend() {
    check_node

    if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
        [[ "$INSTALL_MODE" != "skip" ]] || die "Frontend dependencies are missing. Run ./start.sh or install them in frontend/."
        log "Installing frontend dependencies..."
        (cd "$FRONTEND_DIR" && npm install)
    elif [[ "$INSTALL_MODE" == "force" ]]; then
        log "Refreshing frontend dependencies..."
        (cd "$FRONTEND_DIR" && npm install)
    else
        ok "Frontend dependencies already prepared"
    fi
}

migrate_backend() {
    log "Applying database migrations..."
    if ! (cd "$SCRIPT_DIR" && "$BACKEND_VENV/bin/alembic" -c "$BACKEND_DIR/alembic.ini" upgrade head); then
        die "Database migration failed. Check backend/.env and the Alembic revision before starting the API."
    fi
    ok "Database schema is current"
}

port_in_use() {
    command -v lsof >/dev/null 2>&1 && lsof -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1
}

check_ports() {
    [[ "$RUN_BACKEND" -eq 0 ]] || ! port_in_use "$BACKEND_PORT" || die "Port $BACKEND_PORT is already in use. Choose another with --backend-port."
    [[ "$RUN_FRONTEND" -eq 0 ]] || ! port_in_use "$FRONTEND_PORT" || die "Port $FRONTEND_PORT is already in use. Choose another with --frontend-port."
}

cleanup() {
    local exit_code=$?
    trap - EXIT INT TERM

    ((${#SERVICE_PIDS[@]})) && printf '\n%s\n' "${YELLOW}Stopping local services...${NC}"
    local pid
    for pid in "${SERVICE_PIDS[@]}"; do
        kill "$pid" 2>/dev/null || true
    done
    for pid in "${SERVICE_PIDS[@]}"; do
        wait "$pid" 2>/dev/null || true
    done
    exit "$exit_code"
}

start_service() {
    local name="$1"
    shift
    "$@" &
    SERVICE_NAMES+=("$name")
    SERVICE_PIDS+=("$!")
}

run_backend() {
    cd "$BACKEND_DIR"
    exec "$BACKEND_VENV/bin/uvicorn" main:app --reload --reload-exclude venv --host "$HOST" --port "$BACKEND_PORT" --no-access-log
}

run_frontend() {
    cd "$FRONTEND_DIR"
    exec npm run dev -- --port "$FRONTEND_PORT"
}

run_market_worker() {
    cd "$BACKEND_DIR"
    local consecutive_failures=0

    while true; do
        if "$BACKEND_VENV/bin/python" job_worker_cli.py --queue market --limit 10 --recover-stale >/dev/null; then
            consecutive_failures=0
        else
            consecutive_failures=$((consecutive_failures + 1))
            warn "Market-data worker failed ($consecutive_failures/3)."
            [[ "$consecutive_failures" -lt 3 ]] || return 1
        fi
        sleep 5
    done
}

monitor_services() {
    local index pid
    while true; do
        for index in "${!SERVICE_PIDS[@]}"; do
            pid="${SERVICE_PIDS[$index]}"
            if ! kill -0 "$pid" 2>/dev/null; then
                wait "$pid" 2>/dev/null || true
                die "${SERVICE_NAMES[$index]} process stopped unexpectedly."
            fi
        done
        sleep 2
    done
}

parse_args() {
    while [[ "$#" -gt 0 ]]; do
        case "$1" in
            --backend-only)
                RUN_BACKEND=1
                RUN_FRONTEND=0
                ;;
            --frontend-only)
                RUN_BACKEND=0
                RUN_FRONTEND=1
                RUN_MARKET_WORKER=0
                ;;
            --no-market-worker)
                RUN_MARKET_WORKER=0
                ;;
            --skip-install)
                INSTALL_MODE="skip"
                ;;
            --install)
                INSTALL_MODE="force"
                ;;
            --backend-port|--frontend-port|--host)
                [[ "$#" -ge 2 ]] || die "$1 requires a value."
                case "$1" in
                    --backend-port) BACKEND_PORT="$2" ;;
                    --frontend-port) FRONTEND_PORT="$2" ;;
                    --host) HOST="$2" ;;
                esac
                shift
                ;;
            -h|--help)
                usage
                exit 0
                ;;
            *)
                die "Unknown option: $1"
                ;;
        esac
        shift
    done
}

main() {
    parse_args "$@"

    printf '%s\n' "${CYAN}========================================${NC}"
    printf '%s\n' "${WHITE}  $APP_NAME Local Startup${NC}"
    printf '%s\n\n' "${CYAN}========================================${NC}"
    [[ -d "$BACKEND_DIR" ]] || die "backend/ directory not found."
    [[ -d "$FRONTEND_DIR" ]] || die "frontend/ directory not found."

    [[ "$RUN_BACKEND" -eq 0 ]] || setup_backend
    [[ "$RUN_FRONTEND" -eq 0 ]] || setup_frontend
    [[ "$RUN_BACKEND" -eq 0 ]] || migrate_backend

    check_ports
    trap cleanup EXIT INT TERM

    if [[ "$RUN_BACKEND" -eq 1 ]]; then
        log "Starting backend on http://localhost:$BACKEND_PORT"
        start_service backend run_backend
        if [[ "$RUN_MARKET_WORKER" -eq 1 ]]; then
            log "Starting local market-data worker"
            start_service "market worker" run_market_worker
        fi
    fi

    if [[ "$RUN_FRONTEND" -eq 1 ]]; then
        log "Starting frontend on http://localhost:$FRONTEND_PORT"
        start_service frontend run_frontend
    fi

    printf '\n%s\n' "${GREEN}Services are starting.${NC}"
    [[ "$RUN_FRONTEND" -eq 0 ]] || printf '%s\n' "Frontend: http://localhost:$FRONTEND_PORT"
    [[ "$RUN_BACKEND" -eq 0 ]] || printf '%s\n' "Backend:  http://localhost:$BACKEND_PORT"
    [[ "$RUN_BACKEND" -eq 0 ]] || printf '%s\n' "API docs: http://localhost:$BACKEND_PORT/docs"
    printf '%s\n' "Press Ctrl+C to stop."
    monitor_services
}

main "$@"
