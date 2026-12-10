#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

echo "=== BenchmarkAgent Laptop Setup (Standardized 4-Core Suite) ==="

missing_pkgs=()
command -v python3 >/dev/null 2>&1 || missing_pkgs+=(python3 python3-venv)
command -v git >/dev/null 2>&1 || missing_pkgs+=(git)
command -v gcc >/dev/null 2>&1 || missing_pkgs+=(build-essential)
command -v make >/dev/null 2>&1 || missing_pkgs+=(make)
command -v perl >/dev/null 2>&1 || missing_pkgs+=(perl)
command -v sysbench >/dev/null 2>&1 || missing_pkgs+=(sysbench)
command -v fio >/dev/null 2>&1 || missing_pkgs+=(fio)
command -v ping >/dev/null 2>&1 || missing_pkgs+=(iputils-ping)
command -v taskset >/dev/null 2>&1 || missing_pkgs+=(util-linux)

if [ ${#missing_pkgs[@]} -gt 0 ]; then
    echo ""
    echo "Missing system packages detected: ${missing_pkgs[*]}"
    echo "Install them first with:"
    echo "  sudo apt update && sudo apt install -y ${missing_pkgs[*]}"
    exit 1
fi

if [ ! -d "venv" ]; then
    echo "Creating Python virtual environment in ./venv..."
    python3 -m venv venv
fi

echo "Installing Python dependencies..."
./venv/bin/pip install -q -r requirements.txt

if [ -f "./multichase/Makefile" ]; then
    if [ ! -x "./multichase/multichase" ] || [ ! -x "./multichase/multiload" ] || [ ! -x "./multichase/pingpong" ] || [ ! -x "./multichase/fairness" ]; then
        echo "Compiling bundled Google Multichase in ./multichase..."
        make -C ./multichase
    fi
elif [ ! -x "./multichase/multichase" ] && [ ! -x "$HOME/multichase/multichase" ] && [ ! -x "$HOME/sunil/multichase/multichase" ]; then
    echo "Cloning and compiling Google Multichase into ./multichase..."
    git clone https://github.com/google/multichase.git ./multichase
    make -C ./multichase
fi

mkdir -p peer_reports
if [ ! -f ".env" ] && [ -f ".env.example" ]; then
    echo ""
    echo "Optional: copy .env.example to .env and add your AI API key if needed:"
    echo "  cp .env.example .env"
fi

echo ""
echo "Setup complete! Detected compiler: $(gcc --version | head -n 1)"
echo "WSL logical CPUs: $(nproc) (defaults to <=4 cores for fair peer comparisons; supports 'on N cores' or 'all cores')"
echo "Run the agent with: ./run_agent.sh"
