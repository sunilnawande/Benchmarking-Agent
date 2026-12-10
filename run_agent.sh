#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [ ! -f "venv/bin/activate" ]; then
    echo "Virtual environment not found. Run ./setup_laptop.sh first."
    exit 1
fi

source venv/bin/activate
exec python ai_agent.py "$@"
