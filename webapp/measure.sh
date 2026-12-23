#!/usr/bin/env bash
# Measures the app on a throwaway copy of real data (scripts/measure.py; ./measure.sh --help lists the options).
# Runs in a scope of its own, held to 4 GB, so it cannot starve the desktop.
set -euo pipefail
cd "$(dirname "$0")"
exec systemd-run --user --scope -q -p MemoryMax=4G -p MemorySwapMax=0 env PYTHONPATH=src ../.venv/bin/python scripts/measure.py "$@"
