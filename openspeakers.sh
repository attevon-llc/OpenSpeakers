#!/bin/bash
# =============================================================================
# OpenSpeakers Management CLI
# =============================================================================
#
# A self-contained management script for all OpenSpeakers operations.
# Run from the project root — it automatically cd's to the script directory.
#
# USAGE
#   ./openspeakers.sh <command> [subcommand] [options]
#
# QUICK START
#   ./openspeakers.sh start              # Start everything with GPU workers
#   ./openspeakers.sh start dev          # Start core services only (no GPU)
#   ./openspeakers.sh start build        # Build images then start (first run)
#   ./openspeakers.sh stop               # Stop all services
#   ./openspeakers.sh status             # Show container status
#   ./openspeakers.sh health             # Health check all services
#
# SERVICE LOGS
#   ./openspeakers.sh logs               # Tail all service logs
#   ./openspeakers.sh logs backend       # Tail a specific service
#   ./openspeakers.sh logs worker-fish   # Tail Fish Speech worker
#   ./openspeakers.sh restart backend    # Restart one service without full stop
#
# WORKER MANAGEMENT
#   ./openspeakers.sh workers status              # Show every worker's state
#   ./openspeakers.sh workers logs worker-orpheus # Tail Orpheus worker logs
#   ./openspeakers.sh workers restart             # Restart all workers
#   ./openspeakers.sh workers restart worker-qwen3
#   ./openspeakers.sh workers rebuild worker-f5   # Rebuild image + restart
#
# DATABASE
#   ./openspeakers.sh db migrate          # Apply pending Alembic migrations
#   ./openspeakers.sh db revision "msg"   # Generate a new migration file
#   ./openspeakers.sh db backup           # Dump DB to backups/ (custom format, voiceprints included)
#   ./openspeakers.sh db restore backups/openspeakers_20260101_120000.dump
#   ./openspeakers.sh db reset            # Drop + recreate DB (destructive!)
#
# DEVELOPMENT
#   ./openspeakers.sh shell backend       # Bash in backend container
#   ./openspeakers.sh shell db            # psql session
#   ./openspeakers.sh shell redis         # redis-cli session
#   ./openspeakers.sh shell worker-dia    # Bash in Dia worker
#   ./openspeakers.sh build               # Build all images (no start)
#   ./openspeakers.sh build worker-kokoro # Rebuild one image
#   ./openspeakers.sh gpu                 # Show nvidia-smi output
#
# TESTING
#   ./openspeakers.sh test models         # Smoke-test all deployed TTS models
#   ./openspeakers.sh test backend        # Run pytest in backend container
#   ./openspeakers.sh test frontend       # Run npm run check in frontend
#
# MAINTENANCE
#   ./openspeakers.sh clean               # Remove this project's stopped containers + dangling images
#   ./openspeakers.sh purge               # Remove all containers, volumes, images (!)
#
# WORKERS & QUEUES
#   worker          tts              VibeVoice 0.5B, VibeVoice 1.5B
#   worker-kokoro   tts.kokoro       Kokoro 82M dedicated (standby; OpenAI-compat endpoint)
#   worker-fish     tts.fish-speech  Fish Audio S2-Pro
#   worker-qwen3    tts.qwen3        Qwen3 TTS 1.7B
#   worker-f5       tts.f5-tts       F5-TTS, Chatterbox, CosyVoice 2.0, Parler TTS Mini
#   worker-orpheus  tts.orpheus      Orpheus 3B
#   worker-dia      tts.dia          Dia 1.6B
#   worker-asr      tts.asr          faster-whisper (CPU by default)
#
# NOTES
#   - The script reads .env from the project root if present; COMPOSE_FILE there selects the compose
#     files (dev, offline, Docker Hub, Open WebUI network).
#   - docker compose (v2) is required — the old docker-compose (v1) is not supported.
#   - Run scripts/download-models.sh first, then 'start build'.
#
# =============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# .env is read key by key and never executed: Compose reads it itself.
# shellcheck source=scripts/lib/env.sh
. scripts/lib/env.sh
COMPOSE_FILE="$(setting COMPOSE_FILE)"
ALLOWED_GPUS="$(setting ALLOWED_GPUS)"
BACKEND_PORT="$(setting BACKEND_PORT 8080)"
FRONTEND_PORT="$(setting FRONTEND_PORT 5200)"
POSTGRES_DB="$(setting POSTGRES_DB openspeakers)"
POSTGRES_USER="$(setting POSTGRES_USER openspeakers)"

#######################
# COLORS & LOGGING
#######################

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
MAGENTA='\033[0;35m'
BOLD='\033[1m'
NC='\033[0m'

log_info() { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[OK]${NC} $1"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }
log_step() { echo -e "${CYAN}[STEP]${NC} $1"; }
log_header() {
    echo ""
    echo -e "${BOLD}${MAGENTA}=== $1 ===${NC}"
    echo ""
}

#######################
# COMPOSE FILE HELPERS
#######################

WORKERS=(worker worker-kokoro worker-fish worker-qwen3 worker-f5 worker-orpheus worker-dia worker-asr)

# compose_args <gpu:true|false> [dev|offline]: sets COMPOSE.
# COMPOSE_FILE from .env picks the files; without a GPU the GPU files are left out of it. The dev and
# offline modes choose their own files.
compose_args() {
    COMPOSE=(docker compose)
    local overlay="" file files=()
    case "${2:-}" in
        dev) overlay=docker-compose.override.yml ;;
        offline) overlay=docker-compose.offline.yml ;;
    esac
    if [[ -z "$overlay" && -n "${COMPOSE_FILE:-}" ]]; then
        [[ "$1" != true ]] || return 0
        IFS=':' read -ra files <<< "$COMPOSE_FILE"
        for file in "${files[@]}"; do
            case "${file##*/}" in
                docker-compose.gpu.yml | docker-compose.multigpu.yml) ;;
                *) COMPOSE+=(-f "$file") ;;
            esac
        done
        return 0
    fi
    COMPOSE+=(-f docker-compose.yml -f "${overlay:-docker-compose.override.yml}")
    [[ "$1" != true ]] || COMPOSE+=(-f docker-compose.gpu.yml)
    [[ "$1" != true || "${ALLOWED_GPUS:-}" != *,* ]] || COMPOSE+=(-f docker-compose.multigpu.yml)
}

# rebuild <service>: build its image and recreate it, with COMPOSE as compose_args set it.
# worker-kokoro has no build of its own: it runs the image `worker` builds.
rebuild() {
    [[ "$1" != worker-kokoro ]] || "${COMPOSE[@]}" build worker
    "${COMPOSE[@]}" up -d --build "$1"
}

#######################
# HARDWARE DETECTION
#######################

check_docker() {
    if ! docker info > /dev/null 2>&1; then
        log_error "Docker is not running. Please start Docker and try again."
        exit 1
    fi
}

check_gpu() {
    command -v nvidia-smi > /dev/null 2>&1 && nvidia-smi > /dev/null 2>&1
}

check_nvidia_docker() {
    docker info --format '{{json .Runtimes}}' 2> /dev/null | grep -q '"nvidia"'
}

detect_hardware() {
    log_header "Detecting Hardware"

    if check_gpu; then
        GPU_INFO=$(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader 2> /dev/null | head -1)
        log_success "NVIDIA GPU: $GPU_INFO"

        if check_nvidia_docker; then
            log_success "NVIDIA Container Toolkit: available"
            export GPU_ENABLED="true"
        else
            log_warn "NVIDIA Container Toolkit not found — GPU workers will not start"
            log_info "Install: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html"
            export GPU_ENABLED="false"
        fi
    else
        log_info "No NVIDIA GPU detected — running without GPU workers"
        export GPU_ENABLED="false"
    fi
}

#######################
# DIRECTORY SETUP
#######################

# Every folder the containers mount: Docker would make a missing one owned by root.
create_required_dirs() {
    local DIRS=() DIR
    DIRS+=("$(setting MODEL_STORE_DIR ./model_store)")
    DIRS+=("$(setting AUDIO_OUTPUT_DIR ./audio_output)")
    DIRS+=("$(setting VIBEVOICE_REPO_PATH ./vibevoice-repo)")
    DIRS+=(backups)
    for DIR in "${DIRS[@]}"; do
        if [ ! -d "$DIR" ]; then
            mkdir -p "$DIR"
            log_info "Created: $DIR"
        fi
    done
}

#######################
# ACCESS INFO
#######################

print_access_info() {
    echo ""
    log_header "Access URLs"
    echo -e "  Frontend UI:      ${CYAN}http://localhost:${FRONTEND_PORT:-5200}${NC}"
    echo -e "  Backend API:      ${CYAN}http://localhost:${BACKEND_PORT:-8080}/api${NC}"
    echo -e "  Swagger Docs:     ${CYAN}http://localhost:${BACKEND_PORT:-8080}/docs${NC}"
    echo -e "  ReDoc:            ${CYAN}http://localhost:${BACKEND_PORT:-8080}/redoc${NC}"
    echo -e "  OpenAI Compat:    ${CYAN}http://localhost:${BACKEND_PORT:-8080}/v1/audio/speech${NC}"
    echo ""
}

#######################
# SERVICE COMMANDS
#######################

start_services() {
    local MODE="${1:-gpu}"

    log_header "Starting OpenSpeakers ($MODE mode)"
    check_docker
    detect_hardware
    create_required_dirs

    case "$MODE" in
        gpu | build)
            compose_args "$GPU_ENABLED"
            if [[ "$GPU_ENABLED" != "true" ]]; then
                log_warn "GPU not available — starting core services only"
                local build_flag=()
                [[ "$MODE" != build ]] || build_flag=(--build)
                "${COMPOSE[@]}" up -d "${build_flag[@]}" postgres redis backend frontend
            elif [[ "$MODE" == build ]]; then
                log_step "Building and starting all services..."
                "${COMPOSE[@]}" up -d --build
            else
                log_step "Starting all services with GPU workers..."
                "${COMPOSE[@]}" up -d
            fi
            ;;
        dev | development)
            log_step "Starting core services (no GPU workers)..."
            compose_args false dev
            "${COMPOSE[@]}" up -d postgres redis backend frontend
            ;;
        offline)
            log_step "Starting in offline mode..."
            compose_args "$GPU_ENABLED" offline
            "${COMPOSE[@]}" up -d
            ;;
        *)
            log_error "Unknown mode: $MODE"
            log_info "Available modes: gpu (default), dev, offline, build"
            exit 1
            ;;
    esac

    log_step "Waiting for services to be ready..."
    sleep 5
    show_status
    print_access_info
}

stop_services() {
    log_header "Stopping OpenSpeakers"
    check_docker
    compose_args true
    "${COMPOSE[@]}" down
    log_success "All services stopped"
}

restart_services() {
    local SERVICE="${1:-}"

    log_header "Restarting OpenSpeakers"
    check_docker

    if [ -n "$SERVICE" ]; then
        log_step "Restarting $SERVICE..."
        docker compose restart "$SERVICE"
        log_success "$SERVICE restarted"
    else
        docker compose restart
        log_success "All services restarted"
    fi

    show_status
}

show_status() {
    log_header "Service Status"
    docker compose ps
}

view_logs() {
    local SERVICE="${1:-}"
    local LINES="${2:-100}"

    if [ -z "$SERVICE" ]; then
        log_info "Streaming all service logs (Ctrl+C to exit)..."
        docker compose logs -f --tail="$LINES"
    else
        log_info "Streaming logs for $SERVICE (Ctrl+C to exit)..."
        docker compose logs -f --tail="$LINES" "$SERVICE"
    fi
}

#######################
# HEALTH CHECK
#######################

health_check() {
    log_header "Health Check"
    local ALL_HEALTHY=true

    _check_service() {
        local NAME="$1"
        local CHECK_CMD="$2"
        echo -n "  $NAME: "
        if eval "$CHECK_CMD" > /dev/null 2>&1; then
            echo -e "${GREEN}healthy${NC}"
        else
            echo -e "${RED}unhealthy${NC}"
            ALL_HEALTHY=false
        fi
    }

    _check_service "Backend API" \
        "docker compose exec -T backend curl -sf http://localhost:8080/health"
    _check_service "PostgreSQL" \
        "docker compose exec -T postgres pg_isready -U ${POSTGRES_USER:-openspeakers}"
    _check_service "Redis" \
        "docker compose exec -T redis redis-cli ping"

    echo ""
    echo -e "  ${BOLD}Workers:${NC}"
    for W in "${WORKERS[@]}"; do
        echo -n "  $W: "
        if docker compose ps "$W" 2> /dev/null | grep -q "Up"; then
            echo -e "${GREEN}running${NC}"
        else
            echo -e "${YELLOW}not running${NC}"
        fi
    done

    echo ""
    if [ "$ALL_HEALTHY" = true ]; then
        log_success "Core services healthy"
    else
        log_warn "One or more core services are unhealthy"
        return 1
    fi
}

#######################
# WORKER COMMANDS
#######################

workers_cmd() {
    local SUBCMD="${1:-status}"
    shift || true

    case "$SUBCMD" in
        status)
            log_header "Worker Status"
            for W in "${WORKERS[@]}"; do
                echo -n "  $W: "
                if docker compose ps "$W" 2> /dev/null | grep -q "Up"; then
                    echo -e "${GREEN}up${NC}"
                else
                    echo -e "${YELLOW}stopped${NC}"
                fi
            done
            echo ""
            ;;
        logs)
            local WORKER="${1:-worker}"
            log_info "Streaming $WORKER logs..."
            docker compose logs -f --tail=100 "$WORKER"
            ;;
        restart)
            local WORKER="${1:-}"
            if [ -n "$WORKER" ]; then
                log_step "Restarting $WORKER..."
                docker compose restart "$WORKER"
                log_success "$WORKER restarted"
            else
                log_step "Restarting all workers..."
                for W in "${WORKERS[@]}"; do
                    if docker compose ps "$W" 2> /dev/null | grep -q "Up"; then
                        docker compose restart "$W"
                        log_success "$W restarted"
                    fi
                done
            fi
            ;;
        rebuild)
            local WORKER="${1:-}"
            if [ -n "$WORKER" ]; then
                log_step "Rebuilding and restarting $WORKER..."
                compose_args true
                rebuild "$WORKER"
                log_success "$WORKER rebuilt"
            else
                log_error "Please specify a worker (e.g. worker, worker-kokoro, worker-fish)"
                exit 1
            fi
            ;;
        *)
            log_error "Unknown workers subcommand: $SUBCMD"
            log_info "Available: status, logs [worker], restart [worker], rebuild <worker>"
            exit 1
            ;;
    esac
}

#######################
# DATABASE COMMANDS
#######################

# The services that write to the database, and which of them run now (db_start_writers restarts them).
DB_WRITERS_RUNNING=()
db_stop_writers() {
    local service
    DB_WRITERS_RUNNING=()
    for service in $(docker compose ps --services --status running); do
        [[ "$service" == backend || "$service" == worker* ]] && DB_WRITERS_RUNNING+=("$service")
    done
    if [ ${#DB_WRITERS_RUNNING[@]} -gt 0 ]; then
        docker compose stop "${DB_WRITERS_RUNNING[@]}"
    fi
    docker compose up -d --wait postgres
}

# An empty database in the running server, under the container's own POSTGRES_USER and POSTGRES_DB.
db_recreate() {
    docker compose exec -T postgres sh -c \
        'dropdb --force -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
}

db_start_writers() {
    local service others=()
    docker compose up -d --wait backend
    for service in "${DB_WRITERS_RUNNING[@]}"; do
        [[ "$service" == backend ]] || others+=("$service")
    done
    if [ ${#others[@]} -gt 0 ]; then
        docker compose up -d "${others[@]}"
    fi
}

db_cmd() {
    local SUBCMD="${1:-}"
    shift || true

    case "$SUBCMD" in
        migrate)
            log_header "Running DB Migrations"
            docker compose exec -T backend alembic upgrade head
            log_success "Migrations complete"
            ;;
        revision)
            local MSG="${1:-auto}"
            log_header "Creating Migration"
            docker compose exec -T backend alembic revision --autogenerate -m "$MSG"
            log_success "Migration created"
            ;;
        reset)
            log_header "Resetting Database"
            log_warn "This deletes ALL job history and voice profiles (voiceprints included)."
            log_info "Audio files in the audio output folder are kept."
            echo -n "Type 'yes' to confirm: "
            read -r confirm
            if [ "$confirm" != "yes" ]; then
                log_info "Cancelled"
                exit 0
            fi
            db_stop_writers
            db_recreate
            # The backend applies the migrations when it starts.
            db_start_writers
            log_success "Database reset complete"
            ;;
        backup)
            log_header "Backing Up Database"
            local TIMESTAMP
            TIMESTAMP=$(date +%Y%m%d_%H%M%S)
            local FILE="backups/openspeakers_${TIMESTAMP}.dump"
            mkdir -p backups
            if ! docker compose exec -T postgres sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$FILE"; then
                rm -f "$FILE"
                log_error "Backup failed"
                exit 1
            fi
            log_success "Backup saved: $FILE"
            ;;
        restore)
            local FILE="${1:-}"
            if [ -z "$FILE" ]; then
                log_error "Usage: db restore <backup-file.dump | backup-file.sql>"
                exit 1
            fi
            if [ ! -f "$FILE" ]; then
                log_error "File not found: $FILE"
                exit 1
            fi
            log_header "Restoring Database"
            log_warn "This replaces the database with $FILE."
            echo -n "Type 'yes' to confirm: "
            read -r confirm
            if [ "$confirm" != "yes" ]; then
                log_info "Cancelled"
                exit 0
            fi
            db_stop_writers
            local status=0
            case "$FILE" in
                # 0.2.0 backups are plain SQL with no DROP statements, so they load into an empty
                # database; the first error stops the load instead of half-applying it.
                *.sql)
                    db_recreate || status=$?
                    [ "$status" -ne 0 ] || docker compose exec -T postgres sh -c \
                        'psql -v ON_ERROR_STOP=1 -q -U "$POSTGRES_USER" "$POSTGRES_DB"' < "$FILE" || status=$?
                    ;;
                *)
                    docker compose exec -T postgres sh -c \
                        'pg_restore --clean --if-exists --exit-on-error --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
                        < "$FILE" || status=$?
                    ;;
            esac
            if [ "$status" -ne 0 ]; then
                log_error "Restore of $FILE failed (exit $status); the backend and workers stay stopped."
                exit 1
            fi
            db_start_writers
            log_success "Restored from $FILE"
            ;;
        *)
            log_error "Unknown db subcommand: $SUBCMD"
            log_info "Available: migrate, revision [msg], reset, backup, restore <file>"
            exit 1
            ;;
    esac
}

#######################
# SHELL / DEV COMMANDS
#######################

open_shell() {
    local SERVICE="${1:-backend}"

    log_info "Opening shell in $SERVICE..."
    case "$SERVICE" in
        backend | worker | worker-*)
            docker compose exec "$SERVICE" /bin/bash || docker compose exec "$SERVICE" /bin/sh
            ;;
        db | postgres)
            docker compose exec postgres psql \
                -U "${POSTGRES_USER:-openspeakers}" \
                "${POSTGRES_DB:-openspeakers}"
            ;;
        redis)
            docker compose exec redis redis-cli
            ;;
        frontend)
            docker compose exec frontend /bin/sh
            ;;
        *)
            docker compose exec "$SERVICE" /bin/bash || docker compose exec "$SERVICE" /bin/sh
            ;;
    esac
}

#######################
# BUILD COMMANDS
#######################

build_containers() {
    local SERVICE="${1:-}"

    log_header "Building Containers"
    detect_hardware

    compose_args "$GPU_ENABLED"

    if [ -n "$SERVICE" ]; then
        log_step "Rebuilding $SERVICE..."
        rebuild "$SERVICE"
        log_success "$SERVICE rebuilt and restarted"
    else
        log_step "Building all containers..."
        "${COMPOSE[@]}" build
        log_success "Build complete — run 'start' to apply"
    fi
}

#######################
# TEST COMMAND
#######################

run_tests() {
    local TARGET="${1:-models}"

    case "$TARGET" in
        models)
            log_header "Testing All Models"
            log_info "Running scripts/test_all_models.py (may take several minutes)..."
            python3 scripts/test_all_models.py
            ;;
        backend)
            log_header "Running Backend Tests"
            docker compose exec -T backend pytest tests/ -v
            ;;
        frontend)
            log_header "Running Frontend Type Check"
            docker compose exec -T frontend npm run check
            ;;
        *)
            log_error "Unknown test target: $TARGET"
            log_info "Available: models (default), backend, frontend"
            exit 1
            ;;
    esac
}

#######################
# GPU STATUS
#######################

gpu_status() {
    log_header "GPU Status"
    if check_gpu; then
        nvidia-smi
    else
        log_warn "nvidia-smi not available"
    fi
}

#######################
# CLEAN / PURGE
#######################

# Only this project's: other projects on the machine keep their containers and images.
clean_up() {
    log_header "Cleaning Up"
    local project
    project="$(docker compose config | sed -n 's/^name: //p')"
    if [[ -z "$project" ]]; then
        log_error "Could not read the Compose project name; nothing was removed."
        exit 1
    fi
    log_step "Removing stopped containers of $project..."
    docker compose rm -f
    log_step "Removing dangling images of $project..."
    docker image prune -f --filter "label=com.docker.compose.project=$project"
    log_success "Cleanup complete"
}

purge_all() {
    log_header "Purge All Data"
    log_warn "This will remove ALL containers, named volumes, and built images!"
    echo -n "Type 'yes' to confirm: "
    read -r confirm
    if [ "$confirm" != "yes" ]; then
        log_info "Cancelled"
        exit 0
    fi
    compose_args true
    "${COMPOSE[@]}" down -v --rmi all
    log_success "Purge complete"
}

#######################
# HELP
#######################

show_help() {
    echo ""
    echo -e "${BOLD}OpenSpeakers Management CLI${NC}"
    echo "======================================="
    echo ""
    echo "Usage: ./openspeakers.sh <command> [options]"
    echo ""
    echo -e "${CYAN}Service Commands:${NC}"
    echo "  start [mode]            Start services (modes: gpu*, dev, offline, build)"
    echo "  stop                    Stop all services"
    echo "  restart [service]       Restart all services, or a specific one"
    echo "  status                  Show container status"
    echo "  logs [service]          Stream logs (all services by default)"
    echo "  health                  Health check all services"
    echo ""
    echo -e "${CYAN}Worker Commands:${NC}"
    echo "  workers status          Show status of all GPU workers"
    echo "  workers logs [worker]   Stream logs for a worker (default: worker)"
    echo "  workers restart [w]     Restart all workers, or a specific one"
    echo "  workers rebuild <w>     Rebuild and restart a specific worker"
    echo ""
    echo -e "${CYAN}Database Commands:${NC}"
    echo "  db migrate              Apply pending Alembic migrations"
    echo "  db revision [msg]       Generate a new migration"
    echo "  db reset                Drop and recreate the database (destructive)"
    echo "  db backup               Dump database to backups/"
    echo "  db restore <file>       Restore from a backup file"
    echo ""
    echo -e "${CYAN}Build Commands:${NC}"
    echo "  build [service]         Build all images, or rebuild a single service"
    echo ""
    echo -e "${CYAN}Development Commands:${NC}"
    echo "  shell [service]         Open a shell (backend, db, redis, worker-*)"
    echo "  test [target]           Run tests (models*, backend, frontend)"
    echo "  gpu                     Show nvidia-smi GPU status"
    echo ""
    echo -e "${CYAN}Maintenance Commands:${NC}"
    echo "  clean                   Remove this project's stopped containers and dangling images"
    echo "  purge                   Remove all containers, volumes, and images"
    echo ""
    echo -e "${CYAN}Workers:${NC}"
    echo "  worker          tts queue       VibeVoice 0.5B, VibeVoice 1.5B"
    echo "  worker-kokoro   tts.kokoro      Kokoro 82M (standby — OpenAI-compat endpoint)"
    echo "  worker-fish     tts.fish-speech Fish Audio S2-Pro"
    echo "  worker-qwen3    tts.qwen3       Qwen3 TTS 1.7B"
    echo "  worker-f5       tts.f5-tts      F5-TTS, Chatterbox, CosyVoice 2.0, Parler TTS Mini"
    echo "  worker-orpheus  tts.orpheus     Orpheus 3B"
    echo "  worker-dia      tts.dia         Dia 1.6B"
    echo "  worker-asr      tts.asr         faster-whisper (CPU by default)"
    echo ""
    echo -e "${CYAN}Examples:${NC}"
    echo "  ./openspeakers.sh start              # Start with GPU workers (default)"
    echo "  ./openspeakers.sh start dev          # Start core services only (no GPU)"
    echo "  ./openspeakers.sh start build        # Build images then start"
    echo "  ./openspeakers.sh logs worker-fish   # Stream Fish Speech worker logs"
    echo "  ./openspeakers.sh workers rebuild worker-orpheus"
    echo "  ./openspeakers.sh db backup"
    echo "  ./openspeakers.sh shell backend      # Open backend shell"
    echo "  ./openspeakers.sh test models        # Smoke-test all TTS models"
    echo ""
}

#######################
# MAIN
#######################

if [ $# -eq 0 ]; then
    show_help
    exit 0
fi

COMMAND="$1"
shift

case "$COMMAND" in
    start) start_services "$@" ;;
    stop) stop_services ;;
    restart) restart_services "$@" ;;
    status) show_status ;;
    logs) view_logs "$@" ;;
    health) health_check ;;
    workers) workers_cmd "$@" ;;
    db) db_cmd "$@" ;;
    build) build_containers "$@" ;;
    shell) open_shell "$@" ;;
    test) run_tests "$@" ;;
    gpu) gpu_status ;;
    clean) clean_up ;;
    purge) purge_all ;;
    help | --help | -h) show_help ;;
    *)
        log_error "Unknown command: $COMMAND"
        show_help
        exit 1
        ;;
esac

exit 0
