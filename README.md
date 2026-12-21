# LocalBench

CLI tool for evaluating locally hosted Ollama coding models on practical software-engineering tasks.

## What it does

- Runs benchmark tasks with explicit verification scripts.
- Records agent events and evaluates test success, regression protection and instruction compliance.
- Supports Docker-based isolation. **Local process mode is not a security boundary**; use Docker for untrusted benchmarks and models.
- Provides benchmark discovery and scoring.

## Quick start

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/localbench benchmarks
.venv/bin/python -m pytest -q tests/test_scoring.py tests/test_eventbus.py tests/test_benchmark_discovery.py
```

Ollama is needed for actual model runs. Python 3.11+.

## Verification

26 selected tests passed on 2026-12-21 (scoring, event bus and benchmark discovery). Live model runs and other platforms are not claimed by this check.

Personal AI-assisted software project. Source snapshot prepared for portfolio use; no private model logs, environments or user data included.
