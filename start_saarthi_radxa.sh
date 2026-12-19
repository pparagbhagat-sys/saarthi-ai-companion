#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Linux" ]]; then
    echo "This launcher is for Linux on Radxa Cubie A7A." >&2
    exit 1
fi

if [[ "$(uname -m)" != "aarch64" ]]; then
    echo "Expected 64-bit ARM Linux (aarch64); found $(uname -m)." >&2
    exit 1
fi

PYTHON="${PYTHON:-python3}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "python3 was not found. Install Python 3.9+ and python3-venv." >&2
    exit 1
fi

PY_VERSION="$($PYTHON -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
if ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3, 9))'; then
    echo "Python 3.9 or newer is required; found $PY_VERSION." >&2
    exit 1
fi

if [[ "${1:-}" == "--setup" ]]; then
    if [[ ! -d .venv ]]; then
        "$PYTHON" -m venv .venv
    fi
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/python -m pip install -r requirements.txt
    if [[ ! -f .env ]]; then
        cp .env.example .env
        echo "Created .env. Add your Gemini API key before starting SAARTHI."
    fi
    exit 0
fi

if [[ ! -x .venv/bin/python ]]; then
    echo "Environment not set up. Run: ./start_saarthi_radxa.sh --setup" >&2
    exit 1
fi

exec .venv/bin/python server.py
