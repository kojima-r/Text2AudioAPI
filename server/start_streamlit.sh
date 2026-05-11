#!/usr/bin/env bash
# Start the Streamlit playground client.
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
conda activate "${STREAMLIT_ENV:-audio}"

if ! python -c "import streamlit" >/dev/null 2>&1; then
    echo "streamlit is not installed in env '${STREAMLIT_ENV:-audio}'."
    echo "Install with: pip install streamlit httpx"
    exit 1
fi

export GATEWAY_URL="${GATEWAY_URL:-http://127.0.0.1:8000}"
PORT="${STREAMLIT_PORT:-8501}"
HOST="${STREAMLIT_HOST:-0.0.0.0}"

exec streamlit run streamlit_app.py --server.port "$PORT" --server.address "$HOST"
