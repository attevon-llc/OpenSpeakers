#!/bin/bash
# Vulnerability gate: fail on HIGH and CRITICAL findings, except those in a reasoned allowlist.
#
# usage: trivy_gate.sh [--allowlist FILE] [--severity LIST] [--ignore-unfixed] [--report FILE]
#                      [image|fs|config] TARGET
#   image  scan a built image (default; waits TRIVY_TIMEOUT, 30m)   fs  scan a directory (lockfiles)
#   config scan Dockerfiles and compose files
#   --ignore-unfixed  gate only on what a rebuild or a pin can fix (image and fs)
#   --report FILE     first write the whole result as JSON, unfixed and allowlisted findings included
#
# Allowlist (default scripts/release/trivy-allowlist.txt): one entry per line, `CVE-2025-0001 # reason`.
# A line with no reason is rejected (exit 2). Blank lines and lines that start with # are comments.
# Exit: 0 clean, 1 findings, 2 unusable input or a scan that did not run (never reported as clean).
set -euo pipefail

allowlist="scripts/release/trivy-allowlist.txt"
severity="${SCAN_SEVERITY:-HIGH,CRITICAL}"
report=""
extra=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --allowlist)
            allowlist="$2"; shift 2
            ;;
        --severity)
            severity="$2"; shift 2
            ;;
        --ignore-unfixed)
            extra+=(--ignore-unfixed); shift
            ;;
        --report)
            report="$2"; shift 2
            ;;
        *) break ;;
    esac
done
mode="image"
if [[ "${1:-}" =~ ^(image|fs|config)$ ]]; then
    mode="$1"
    shift
fi
target="${1:-}"
[[ -n "$target" ]] || {
    echo "usage: trivy_gate.sh [options] [image|fs|config] TARGET" >&2; exit 2
}
command -v trivy > /dev/null || {
    echo "trivy_gate: trivy is not installed" >&2; exit 2
}
# `trivy config` has no --ignore-unfixed and would print its usage instead of scanning (0.76).
[[ "$mode" != "config" || ${#extra[@]} -eq 0 ]] || {
    echo "trivy_gate: --ignore-unfixed applies to image and fs scans, not to config" >&2; exit 2
}

ignorefile="$(mktemp)"
trap 'rm -f "$ignorefile"' EXIT
if [[ -f "$allowlist" ]]; then
    lineno=0
    while IFS= read -r line || [[ -n "$line" ]]; do
        lineno=$((lineno + 1))
        [[ -z "${line//[[:space:]]/}" || "$line" =~ ^[[:space:]]*# ]] && continue
        if [[ ! "$line" =~ ^[[:space:]]*([A-Za-z0-9_.:/-]+)[[:space:]]+#[[:space:]]*([^[:space:]].*)$ ]]; then
            echo "trivy_gate: $allowlist:$lineno: expected 'ID # reason' with a reason: $line" >&2
            exit 2
        fi
        echo "${BASH_REMATCH[1]}" >> "$ignorefile"
    done < "$allowlist"
fi

# Other checkouts (.claude/worktrees) and installed dependencies are not this tree.
skip=(--skip-dirs .claude --skip-dirs .venv --skip-dirs frontend/node_modules --skip-dirs docs-site/node_modules)
# The pip scanner does not know the backend lock names; without this it reads only requirements.txt.
locks='pip:requirements(-worker-[a-z0-9]+)?\.lock$'

# `trivy config` rejects --no-progress and --scanners (0.76) and would print its usage instead of scanning.
args=(--severity "$severity")
case "$mode" in
    image) args+=(--no-progress --scanners vuln --timeout "${TRIVY_TIMEOUT:-30m}") ;;
    fs) args+=(--no-progress --scanners vuln --file-patterns "$locks" "${skip[@]}") ;;
    config) args+=("${skip[@]}") ;;
esac

# Trivy's cache takes one scan at a time, and every project's gate on this machine shares it. A scan that
# finds it locked waits for it (TRIVY_LOCK_WAIT seconds, default 45 min) instead of failing the gate.
errlog="$(mktemp)"
trap 'rm -f "$ignorefile" "$errlog"' EXIT
deadline=$((SECONDS + ${TRIVY_LOCK_WAIT:-2700}))
scan() {
    local status
    while :; do
        status=0
        trivy "$@" 2> "$errlog" || status=$?
        cat "$errlog" >&2
        if [[ "$status" -ne 1 ]] || ! grep -q 'cache may be in use' "$errlog" || ((SECONDS >= deadline)); then
            return "$status"
        fi
        echo "trivy_gate: the trivy cache is in use by another scan; trying again in 30 s" >&2
        sleep 30
    done
}

if [[ -n "$report" ]]; then
    scan "$mode" "${args[@]}" --ignorefile "" --format json --output "$report" "$target" || {
        echo "trivy_gate: could not write the report $report" >&2; exit 2
    }
fi

# Trivy exits 1 for its own errors too, so findings get a code of their own.
status=0
scan "$mode" "${args[@]}" --ignorefile "$ignorefile" --exit-code 10 "${extra[@]}" "$target" || status=$?
case "$status" in
    0) exit 0 ;;
    10) exit 1 ;;
    *)
        echo "trivy_gate: trivy did not finish the scan (exit $status)" >&2
        exit 2
        ;;
esac
