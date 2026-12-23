# shellcheck shell=bash
# Reads the .env beside the compose files the way Compose does, without executing it. Source this
# file, then:
#   setting KEY [DEFAULT]   the environment, else .env, else DEFAULT
#   env_file_value KEY      the value .env holds, whatever the environment says
_ENV_FILE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/.env"

env_file_value() {
    local value
    [[ -f "$_ENV_FILE" ]] || return 0
    value="$(sed -n "s/^$1=//p" "$_ENV_FILE" | tail -n 1)"
    value="${value%$'\r'}"
    # A quoted value ends at its quote; an unquoted one at a comment, which follows a space.
    case "$value" in
        \"*)
            value="${value#\"}"
            value="${value%%\"*}"
            ;;
        \'*)
            value="${value#\'}"
            value="${value%%\'*}"
            ;;
        *)
            value="${value%%[[:space:]]#*}"
            value="${value%"${value##*[![:space:]]}"}"
            ;;
    esac
    printf '%s' "$value"
}

setting() {
    local value="${!1:-}"
    [[ -n "$value" ]] || value="$(env_file_value "$1")"
    printf '%s' "${value:-${2:-}}"
}
