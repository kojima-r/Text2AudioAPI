#!/usr/bin/env bash
# Start AudioX local server in the AudioX conda environment.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Locate conda base without hardcoding a path.
if [ -z "${CONDA_BASE:-}" ]; then
    if [ -n "${CONDA_EXE:-}" ]; then
        CONDA_BASE="$(dirname "$(dirname "$CONDA_EXE")")"
    elif command -v conda >/dev/null 2>&1; then
        CONDA_BASE="$(conda info --base)"
    else
        for dir in "$HOME/miniconda3" "$HOME/anaconda3" "$HOME/miniforge3" "$HOME/mambaforge"; do
            if [ -f "$dir/etc/profile.d/conda.sh" ]; then
                CONDA_BASE="$dir"
                break
            fi
        done
    fi
fi

if [ -z "${CONDA_BASE:-}" ] || [ ! -f "$CONDA_BASE/etc/profile.d/conda.sh" ]; then
    echo "Error: cannot locate conda. Set CONDA_BASE to your conda installation root." >&2
    exit 1
fi

# shellcheck disable=SC1091
source "$CONDA_BASE/etc/profile.d/conda.sh"
conda activate "${AUDIOX_ENV:-AudioX}"

export AUDIOX_HOST="${AUDIOX_HOST:-127.0.0.1}"
export AUDIOX_PORT="${AUDIOX_PORT:-8001}"
export AUDIOX_PRELOAD="${AUDIOX_PRELOAD:-audiox-maf}"

exec python audiox_server.py
