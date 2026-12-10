# BenchmarkAgent

AI-assisted local PC benchmarking, diagnostics, HTML scorecard/report generation, and multi-laptop comparison tool designed for WSL2 (Ubuntu) + Windows.

## Features

- **Google Multichase Suite (6 tests):** Memory latency (`multichase`), Multiload latency (`multiload -c simple`), Memory bandwidth (`multiload`), Loaded latency (`multiload -c chaseload`), Core-to-core communication (`pingpong -u`), and Thread fairness (`fairness`).
- **CPU, Disk & Network Benchmarks:** Single/multi-thread CPU (`sysbench`), safe temporary-file storage I/O (`fio` 256 MiB), ICMP latency (`ping`), and live `/proc` resource snapshots.
- **Standardized 4-Core Fairness:** Caps and pins `sysbench` (`1T` + `4T`), all 6 Google Multichase tests, and `fio` to up to **4 cores (`taskset -c 0-3`)** so 4-core and 12+ thread laptops can be compared fairly on identical settings.
- **Hardware, Compiler & No-Admin GPU Benchmark:** Dynamically reads Windows host specs (`Model / Host`, `Processor`, `Compiler`, `Cores / Threads`, host RAM), WSL-visible RAM, plus Linux/WSL graphics stack and a no-admin native Windows Direct3D 11 GPU compute & readback benchmark (`GFLOP/s` and `MiB/s`).
- **HTML Reports, Scorecard & Portable Peer Export:** Generates [benchmark_report.html](benchmark_report.html), [pc_usage_scorecard.html](pc_usage_scorecard.html), and a shareable `peer_export_<host>.json` for dropping straight into `peer_reports/` on your primary laptop.
- **Flag-Aware Comparisons:** Stores structured `config` metadata with every result and validates matching flags/workloads before computing `%` deltas across historical runs or saved peer reports in `peer_reports/`.
- **Offline-Resilient CLI:** Deterministic local routing for core commands (`run full benchmark`, `launch the report`, `give me scorecard in html format`, `compare all laptops`, etc.) with bounded timeouts on AI calls.

## Quick Laptop Deployment (Clone & Run)

On each laptop in Ubuntu WSL2:

```bash
sudo apt update && sudo apt install -y git sysbench fio iputils-ping build-essential perl
git clone https://github.com/sunilnawande/Benchmarking-Agent.git
cd Benchmarking-Agent
./setup_laptop.sh
./run_agent.sh
```

`setup_laptop.sh` sets up `./venv`, installs `requirements.txt`, and builds the bundled [Google Multichase](https://github.com/google/multichase.git) source in `./multichase` automatically (if you run `python ai_agent.py` directly before `setup_laptop.sh`, the agent also compiles `./multichase` automatically on first run). After running option `1` (`run full benchmark`) or `2` (`run google multichase`), copy the generated `peer_export_<host>.json` into `peer_reports/` on your comparison machine and run option `5` (`compare all laptops`).

Set your AI endpoint environment variables (optional—shortcuts `1`–`9` and local comparison work without an AI key) by copying `.env.example` to `.env`:

```bash
cp .env.example .env
# Then edit .env to set COMPANY_AI_API_KEY (or GROQ_API_KEY)
```

*(What stays local on each machine: `venv/` is created per-laptop by `./setup_laptop.sh`, and `.env` holds your optional local API keys.)*

## Usage

Interactive assistant:

```bash
./run_agent.sh
```

Or run directly via CLI flags:

```bash
./run_agent.sh --full               # Run full benchmark suite & open HTML report
./run_agent.sh --multichase         # Run all 6 Google Multichase tests
./run_agent.sh --report             # Generate & open benchmark_report.html
./run_agent.sh --scorecard          # Generate & open pc_usage_scorecard.html
./run_agent.sh --gpu                # Run WSL + no-admin Windows GPU checks
./run_agent.sh --compare-colleague  # Compare local runs with peer_reports/*
```

From Windows, you can also launch via `launch_wsl_benchmark.bat`.

## Project Structure

- `ai_agent.py` — Interactive CLI, local intent router, suite orchestration, AI client
- `agent.py` — Google Multichase runner, Windows/WSL system info, `benchmark_report.html`
- `cpu_benchmark.py` — `sysbench` single/multi-thread CPU benchmarks
- `system_benchmarks.py` — `fio` disk I/O, `ping` latency, `/proc` snapshot
- `gpu_diagnostics.py` — Read-only WSL/Linux graphics stack check
- `windows_gpu_benchmark.py` / `windows_gpu_benchmark.ps1` — No-admin Windows GPU/DirectX check
- `performance_scoring.py` — V1 heuristic workload-fit scorecard
- `performance_analysis.py` — Evidence-based diagnostics & coverage gaps
- `scorecard_website.py` — `pc_usage_scorecard.html` generator & Windows browser launcher
- `laptop_comparison.py` — Flag-validated peer report comparison (`peer_reports/*`)
- `setup_laptop.sh` / `run_agent.sh` / `launch_wsl_benchmark.bat` — Cross-laptop setup & WSL launchers
- `.env.example` — Optional AI endpoint environment template
- `SKILL.md` — Agent runbook and engineering guardrails
