#!/bin/bash
# OpenSpeakers Setup Script
#
# Handles everything needed for a fresh installation:
#   - Network connectivity check
#   - Pre-flight checks (Docker, GPU, NVIDIA Container Toolkit); without a GPU, the API and UI only
#   - Enables Docker to start on boot
#   - Downloads the compose and config files of one release from GitHub (with retry)
#   - Generates .env with a random database password, API token and the release's image tag
#   - Creates the model_store and audio_output directories with correct permissions
#   - Validates Docker Compose configuration
#   - Pulls images and starts services
#   - Waits for backend health check
#
# Usage (one-liner from a new machine):
#   curl -fsSL https://raw.githubusercontent.com/attevon-llc/OpenSpeakers/main/setup-openspeakers.sh | bash
#
# Or clone and run locally:
#   git clone https://github.com/attevon-llc/OpenSpeakers.git
#   cd OpenSpeakers
#   bash setup-openspeakers.sh
#
# Environment variables:
#   OPENSPEAKERS_DIR        Install directory (default: ./openspeakers)
#   OPENSPEAKERS_UNATTENDED When non-empty, skip all interactive prompts
#   OPENSPEAKERS_VERSION    Release to install, for example 0.3.0 (default: the latest release)
#   OPENSPEAKERS_BRANCH     Take the files from this branch instead of a release (for testing)
#   OPENSPEAKERS_ARCHIVE    Take the files from this source archive URL, file:// included, with the images
#                           of OPENSPEAKERS_VERSION (for testing a release before it is published)

set -e

GITHUB="https://github.com/attevon-llc/OpenSpeakers"
DIR="${OPENSPEAKERS_DIR:-openspeakers}"

# The release to install, without the leading v: OPENSPEAKERS_VERSION, else the latest GitHub release.
resolve_version() {
    if [[ -n "${OPENSPEAKERS_VERSION:-}" ]]; then
        echo "${OPENSPEAKERS_VERSION#v}"
        return
    fi
    curl -fsSL --max-time 10 "https://api.github.com/repos/attevon-llc/OpenSpeakers/releases/latest" \
        | sed -n 's/.*"tag_name": *"v\{0,1\}\([^"]*\)".*/\1/p' | head -1
}

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
CYAN='\033[0;36m'
BLUE='\033[0;34m'
NC='\033[0m'

print_success() { echo -e "${GREEN}✓ $1${NC}"; }
print_warning() { echo -e "${YELLOW}⚠  $1${NC}"; }
print_error() { echo -e "${RED}✗ $1${NC}"; }
print_info() { echo -e "${CYAN}→ $1${NC}"; }
print_header() {
    echo ""
    echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${BLUE}  $1${NC}"
    echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
}

is_unattended() { [[ -n "${OPENSPEAKERS_UNATTENDED:-}" ]]; }

echo ""
echo "╔══════════════════════════════════════╗"
echo "║       OpenSpeakers Setup             ║"
echo "╚══════════════════════════════════════╝"
echo ""

# ── Network check ─────────────────────────────────────────────────────────────

print_header "Checking network connectivity"

check_network() {
    local hosts=("github.com" "hub.docker.com" "huggingface.co")
    local ok=true
    for host in "${hosts[@]}"; do
        if curl -fsSL --max-time 5 "https://$host" &> /dev/null; then
            print_success "Reachable: $host"
        else
            print_warning "Cannot reach: $host"
            ok=false
        fi
    done
    if [[ "$ok" == false ]]; then
        print_error "Some hosts are unreachable. Setup may fail. Check your internet connection."
        if ! is_unattended; then
            read -r -p "Continue anyway? (y/N): " ans < /dev/tty
            [[ "$ans" =~ ^[Yy] ]] || exit 1
        fi
    fi
}

check_network

# ── Pre-flight: Docker ─────────────────────────────────────────────────────────

print_header "Checking Docker"

if ! command -v docker &> /dev/null; then
    print_error "Docker is not installed."
    echo "  Install from: https://docs.docker.com/engine/install/"
    exit 1
fi

if ! docker compose version &> /dev/null; then
    print_error "Docker Compose v2 plugin not found."
    echo "  Install with: sudo apt install docker-compose-plugin"
    exit 1
fi

# Without the group (and not root) `docker info` fails however well the daemon runs.
in_docker_group=true
if [[ "$(id -u)" != 0 ]] && ! groups | grep -qw docker; then
    in_docker_group=false
    print_warning "Your user ($USER) is not in the 'docker' group."
fi

if ! docker info &> /dev/null 2>&1; then
    print_warning "Docker daemon is not reachable — attempting to start it..."
    if command -v systemctl &> /dev/null; then
        sudo systemctl start docker
        sleep 3
    fi
    if ! docker info &> /dev/null 2>&1; then
        if [[ "$in_docker_group" == false ]]; then
            print_error "Cannot reach Docker: your user ($USER) is not in the 'docker' group."
            echo "  Run: sudo usermod -aG docker $USER, log out and in, then run this script again."
        else
            print_error "Could not start Docker. Run: sudo systemctl start docker"
        fi
        exit 1
    fi
fi
print_success "Docker $(docker --version | awk '{print $3}' | tr -d ',')"

# Enable Docker to start on boot (idempotent)
if command -v systemctl &> /dev/null; then
    if ! systemctl is-enabled docker &> /dev/null 2>&1; then
        print_info "Enabling Docker to start on boot..."
        sudo systemctl enable docker
        sudo systemctl enable docker.socket 2> /dev/null || true
        print_success "Docker enabled on boot"
    else
        print_success "Docker already enabled on boot"
    fi
fi

# ── Pre-flight: NVIDIA ─────────────────────────────────────────────────────────

print_header "Checking hardware"

# docker-compose.gpu.yml asks Docker for `runtime: nvidia`: a driver is not enough, the runtime
# must be registered with Docker too.
HAS_GPU=false
GPU_NAME=""
if command -v nvidia-smi &> /dev/null && nvidia-smi &> /dev/null 2>&1; then
    GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader 2> /dev/null | head -1)
    GPU_VRAM=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2> /dev/null | head -1)
    print_success "GPU detected: $GPU_NAME (${GPU_VRAM}MB VRAM)"
    if docker info --format '{{json .Runtimes}}' 2> /dev/null | grep -q '"nvidia"'; then
        HAS_GPU=true
        print_success "Docker has the NVIDIA runtime"
    else
        print_warning "Docker has no NVIDIA runtime."
        echo "  Install the NVIDIA Container Toolkit, then run this script again:"
        echo "  https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html"
    fi
else
    print_warning "NVIDIA GPU not detected."
fi
# The services to pull and start; none named means all of them.
SERVICES=()
if [[ "$HAS_GPU" == false ]]; then
    SERVICES=(postgres redis backend frontend)
    print_warning "Installing the API and web UI only: no model can run without a GPU."
fi

# ── Create install directory ───────────────────────────────────────────────────

print_header "Creating install directory"

print_info "Directory: $(pwd)/$DIR"
mkdir -p "$DIR"
cd "$DIR"

# ── Download files (with retry) ────────────────────────────────────────────────

print_header "Downloading compose and config files"

download_file() {
    local url="$1"
    local dest="$2"
    local max_retries=3
    local retry=0

    while [[ $retry -lt $max_retries ]]; do
        if curl -fsSL -o "$dest" "$url"; then
            # Basic validity check — file must not be empty
            if [[ -s "$dest" ]]; then
                return 0
            fi
            print_warning "Downloaded file appears empty, retrying..."
        else
            print_warning "Download attempt $((retry + 1)) failed for $dest"
        fi
        retry=$((retry + 1))
        if [[ $retry -lt $max_retries ]]; then
            echo "  Retrying in 5 seconds..."
            sleep 5
        fi
    done
    print_error "Failed to download $dest after $max_retries attempts"
    return 1
}

# The compose files and the Docker Hub images must come from the same release: take the files from
# that release's source archive, whatever files it holds.
if [[ -n "${OPENSPEAKERS_BRANCH:-}" ]]; then
    ARCHIVE="$GITHUB/archive/refs/heads/${OPENSPEAKERS_BRANCH}.tar.gz"
    IMAGE_TAG=latest
    print_warning "Files from branch ${OPENSPEAKERS_BRANCH}; images are the latest release and may not match it"
else
    IMAGE_TAG="$(resolve_version)"
    if [[ -z "$IMAGE_TAG" ]]; then
        print_error "Could not find the latest release. Set OPENSPEAKERS_VERSION, for example 0.3.0"
        exit 1
    fi
    ARCHIVE="${OPENSPEAKERS_ARCHIVE:-$GITHUB/archive/refs/tags/v${IMAGE_TAG}.tar.gz}"
    print_info "Release v${IMAGE_TAG}"
fi

SOURCE_DIR="$(mktemp -d)"
trap 'rm -rf "$SOURCE_DIR"' EXIT
download_file "$ARCHIVE" "$SOURCE_DIR/source.tar.gz"
tar -xzf "$SOURCE_DIR/source.tar.gz" -C "$SOURCE_DIR" --strip-components=1

# Every file is checked before one is copied: a release with another layout leaves the folder as it was.
REQUIRED_FILES=(docker-compose.yml docker-compose.prod.yml docker-compose.gpu.yml
    docker-compose.multigpu.yml .env.example scripts/download-models.sh scripts/lib/env.sh
    scripts/db/upgrade-postgres-18.sh)
for file in "${REQUIRED_FILES[@]}"; do
    if [[ ! -f "$SOURCE_DIR/$file" ]]; then
        print_error "These files have no $file: they are older than this setup script."
        echo "  Build from source instead: $GITHUB#build-from-source"
        exit 1
    fi
done
mkdir -p scripts/lib scripts/db configs
for file in "${REQUIRED_FILES[@]}"; do
    cp "$SOURCE_DIR/$file" "$file"
done
cp "$SOURCE_DIR"/configs/*.yaml configs/
for file in docker-compose.openwebui.yml docker-compose.offline.yml; do
    if [[ -f "$SOURCE_DIR/$file" ]]; then
        cp "$SOURCE_DIR/$file" "$file"
    fi
done
chmod +x scripts/download-models.sh scripts/db/upgrade-postgres-18.sh
print_success "Files downloaded"

# ── Generate .env ──────────────────────────────────────────────────────────────

print_header "Configuring environment"

if [[ -f .env ]]; then
    print_warning ".env already exists — skipping generation (delete it to regenerate)"
else
    print_info "Generating .env..."
    compose_files=docker-compose.yml:docker-compose.prod.yml
    [[ "$HAS_GPU" == false ]] || compose_files+=:docker-compose.gpu.yml
    sed "s|^COMPOSE_FILE=.*|COMPOSE_FILE=${compose_files}|" .env.example > .env

    DB_PASSWORD=$(openssl rand -hex 24 2> /dev/null || head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
    sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=${DB_PASSWORD}|" .env
    print_success ".env created with a random database password"
    echo ""
    echo "  Edit .env to configure:"
    echo "    GPU_DEVICE_ID   — which GPU to use (default: 0)"
    echo "    MODEL_STORE_DIR — where the model weights go (default: ./model_store)"
    echo "    FRONTEND_PORT   — UI port (default: 5200)"
    echo "    BACKEND_PORT    — API port (default: 8080)"
    echo "  Orpheus 3B is gated; its token goes on the download command, not in .env:"
    echo "    HF_TOKEN=... ./scripts/download-models.sh --models orpheus-3b"
fi

# shellcheck source=scripts/lib/env.sh
. ./scripts/lib/env.sh

# What COMPOSE_FILE should be for this .env and this machine. 0.2.0 passed its files with -f and left
# the development COMPOSE_FILE and MODEL_CACHE_DIR in .env; without a GPU the GPU files must go.
wanted_compose_file() {
    local current old=false file files=() kept=()
    current="$(env_file_value COMPOSE_FILE)"
    if [[ "$current" == *docker-compose.override.yml* ]] \
        || [[ -n "$(env_file_value MODEL_CACHE_DIR)" && "$current" != *docker-compose.prod.yml* ]]; then
        old=true
        kept=(docker-compose.yml docker-compose.prod.yml)
        [[ "$HAS_GPU" == false ]] || kept+=(docker-compose.gpu.yml)
    fi
    IFS=':' read -ra files <<< "$current"
    for file in "${files[@]}"; do
        case "$file" in
            docker-compose.gpu.yml | docker-compose.multigpu.yml)
                [[ "$HAS_GPU" == true ]] || continue
                ;;
        esac
        if [[ "$old" == true ]]; then
            case "$file" in
                docker-compose.yml | docker-compose.override.yml) continue ;;
                docker-compose.prod.yml | docker-compose.gpu.yml) continue ;;
            esac
        fi
        kept+=("$file")
    done
    (
        IFS=':'
        printf '%s' "${kept[*]}"
    )
}

# An existing COMPOSE_FILE changes only with the user's word.
wanted="$(wanted_compose_file)"
if [[ "$wanted" != "$(env_file_value COMPOSE_FILE)" ]]; then
    print_warning "COMPOSE_FILE in .env does not fit these files and this machine. It should be:"
    echo "COMPOSE_FILE=$wanted"
    ans=""
    is_unattended || read -r -p "Change that line in .env? (y/N): " ans < /dev/tty
    if [[ ! "$ans" =~ ^[Yy] ]]; then
        print_error ".env was left as it is. Set that line, then run this script again."
        exit 1
    fi
    if grep -q '^COMPOSE_FILE=' .env; then
        sed -i "s|^COMPOSE_FILE=.*|COMPOSE_FILE=${wanted}|" .env
    else
        printf '\nCOMPOSE_FILE=%s\n' "$wanted" >> .env
    fi
    print_success "COMPOSE_FILE updated"
fi
if [[ -n "$(env_file_value MODEL_CACHE_DIR)" ]]; then
    print_warning "MODEL_CACHE_DIR is no longer read: weights now come from MODEL_STORE_DIR."
    echo "  To keep the ones you downloaded, see \"Upgrading from 0.2.0\":"
    echo "  https://attevon-llc.github.io/OpenSpeakers/docs/getting-started/install#upgrading-from-020"
fi

# The image tag always follows the files just downloaded, also when an existing .env is kept.
if grep -q '^VERSION=' .env; then
    sed -i "s|^VERSION=.*|VERSION=${IMAGE_TAG}|" .env
else
    printf '\n# Docker Hub image tag: the release the compose files came from.\nVERSION=%s\n' "$IMAGE_TAG" >> .env
fi
print_success "Images: v${IMAGE_TAG}"

# A browser that opens the UI by this machine's name sends that name as Host, which the API refuses
# unless it is listed (a page on another site could otherwise reach the API by DNS rebinding).
if ! grep -q '^ALLOWED_HOSTS=' .env; then
    names="$(hostname -s 2> /dev/null || hostname)"
    full="$(hostname -f 2> /dev/null || true)"
    [[ -n "$full" && "$full" != "$names" && "$full" != localhost* ]] && names="${names},${full}"
    names="${names,,}"
    printf '\n# Names of this machine, for browsers and other callers (see .env.example).\nALLOWED_HOSTS=%s\n' "$names" >> .env
    print_success "Browsers may open the UI as: localhost, an IP address, ${names//,/, }"
fi

# /v1, the OpenAI-compatible API, is open to anyone who reaches the port while API_TOKEN is empty.
# A value already set is never replaced.
if [[ -z "$(env_file_value API_TOKEN)" ]]; then
    token=$(openssl rand -hex 32 2> /dev/null || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
    if grep -q '^API_TOKEN=' .env; then
        sed -i "s|^API_TOKEN=.*|API_TOKEN=${token}|" .env
    else
        printf '\n# The API key /v1 clients must send (see .env.example).\nAPI_TOKEN=%s\n' "$token" >> .env
    fi
    print_success "API_TOKEN generated: /v1 now requires it"
fi

# ── Create data directories ────────────────────────────────────────────────────

print_header "Creating data directories"

# Every folder the containers mount, made here: Docker would make a missing one owned by root.
audio="$(setting AUDIO_OUTPUT_DIR ./audio_output)"
mkdir -p "$audio" "$(setting MODEL_STORE_DIR ./model_store)" \
    "$(setting VIBEVOICE_REPO_PATH ./vibevoice-repo)"
audio="$(cd "$audio" && pwd)"

# The containers run as uid 1000 and write to the audio folder; the others are mounted read-only.
if [[ "$(id -u)" != 1000 ]]; then
    if docker run --rm -v "$audio:/data" busybox:1.37 chown -R 1000:1000 /data; then
        print_success "$audio owned by uid 1000"
    else
        print_warning "Could not set ownership — run: sudo chown -R 1000:1000 $audio"
    fi
fi

# ── Validate Docker Compose config ─────────────────────────────────────────────

print_header "Validating configuration"

if compose_error=$(docker compose config -q 2>&1); then
    print_success "Docker Compose configuration valid"
else
    print_error "Docker Compose configuration validation failed"
    echo "$compose_error" | head -20
    echo ""
    if ! is_unattended; then
        read -r -p "Continue anyway? (y/N): " ans < /dev/tty
        [[ "$ans" =~ ^[Yy] ]] || exit 1
    fi
fi

# ── Pull images ────────────────────────────────────────────────────────────────

print_header "Pulling Docker images"

print_info "Pulling images from Docker Hub (this may take a while on first run)..."
if docker compose pull "${SERVICES[@]}"; then
    print_success "Images pulled"
else
    print_warning "Failed to pull some images — will use cached versions if available"
fi

# ── Start services ─────────────────────────────────────────────────────────────

print_header "Starting OpenSpeakers"

# An install from 0.2.0 or earlier keeps its database in a PostgreSQL 17 volume, which 18 cannot read:
# it is moved first (dump and restore; the old volume is kept). Nothing happens on any other install.
if ! ./scripts/db/upgrade-postgres-18.sh --if-needed; then
    print_error "The database could not be moved to PostgreSQL 18; nothing was deleted."
    echo "  See the messages above, then run ./scripts/db/upgrade-postgres-18.sh again."
    exit 1
fi

docker compose up -d "${SERVICES[@]}"

# ── Wait for backend health ────────────────────────────────────────────────────

BACKEND_PORT="$(setting BACKEND_PORT 8080)"
FRONTEND_PORT="$(setting FRONTEND_PORT 5200)"

print_info "Waiting for backend to become ready..."
max_wait=120
elapsed=0
while [[ $elapsed -lt $max_wait ]]; do
    if curl -fsSL --max-time 3 "http://localhost:${BACKEND_PORT}/health" &> /dev/null; then
        print_success "Backend is ready"
        break
    fi
    sleep 5
    elapsed=$((elapsed + 5))
done

if [[ $elapsed -ge $max_wait ]]; then
    print_warning "Backend did not respond within ${max_wait}s — it may still be starting"
    echo "  Check logs: docker compose logs -f backend"
fi

# ── Summary ────────────────────────────────────────────────────────────────────

echo ""
echo -e "${GREEN}╔══════════════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║    🎉  OpenSpeakers is running!                  ║${NC}"
echo -e "${GREEN}╠══════════════════════════════════════════════════╣${NC}"
echo -e "${GREEN}║                                                  ║${NC}"
echo -e "${GREEN}║  📋 Hardware                                     ║${NC}"
if [[ "$HAS_GPU" == true ]]; then
    echo -e "${GREEN}║    GPU: ${GPU_NAME:0:40}  ║${NC}"
else
    echo -e "${GREEN}║    GPU: none, API and web UI only                ║${NC}"
fi
echo -e "${GREEN}║                                                  ║${NC}"
echo -e "${GREEN}║  🌐 Service URLs                                 ║${NC}"
echo -e "${GREEN}║    UI:   http://localhost:${FRONTEND_PORT}              ║${NC}"
echo -e "${GREEN}║    API:  http://localhost:${BACKEND_PORT}               ║${NC}"
echo -e "${GREEN}║    Docs: http://localhost:${BACKEND_PORT}/docs          ║${NC}"
echo -e "${GREEN}║                                                  ║${NC}"
echo -e "${GREEN}║  📁 Install directory: $(pwd)${NC}"
echo -e "${GREEN}╚══════════════════════════════════════════════════╝${NC}"
echo ""
echo "Open WebUI and other /v1 clients need the API_TOKEN line of $(pwd)/.env as their API key."
echo ""
echo "Download the model weights before the first generation (about 100 GB for all of them):"
echo "  cd $(pwd) && ./scripts/download-models.sh --models kokoro,asr,scoring"
echo "Then restart, so the app lists them:"
echo "  docker compose restart"
echo ""
echo "Useful commands:"
echo "  Logs:    docker compose logs -f"
echo "  Stop:    docker compose down"
echo "  Update:  run this script again from the folder above $(basename "$(pwd)")"
echo ""
