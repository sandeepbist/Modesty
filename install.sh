#!/usr/bin/env bash
set -euo pipefail
if ! command -v python3 >/dev/null 2>&1; then
    echo 'Python is needed by the interactive installer.' >&2
    for arg in "$@"; do
        case "$arg" in --dry-run|--non-interactive|--list-features|--help|-h) exit 1 ;; esac
    done
    read -r -p 'Update Arch and install Python with pacman now? [y/N] ' answer
    case "${answer,,}" in y|yes) sudo pacman -Syu --needed python ;; *) exit 1 ;; esac
fi
exec python3 -B "$(dirname -- "$(realpath -- "$0")")/install.py" "$@"
