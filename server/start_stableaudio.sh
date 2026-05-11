#!/usr/bin/env bash
# Start StableAudio local server in the audio conda environment.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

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
conda activate "${STABLEAUDIO_ENV:-audio}"

export STABLEAUDIO_HOST="${STABLEAUDIO_HOST:-127.0.0.1}"
export STABLEAUDIO_PORT="${STABLEAUDIO_PORT:-8002}"
export STABLEAUDIO_PRELOAD="${STABLEAUDIO_PRELOAD:-stable-audio-open}"

exec python stableaudio_server.py
