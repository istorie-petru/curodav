#!/usr/bin/env bash
# Runs a throwaway Curodav with the clock moved ahead (a year and more) and fails on any error; ./time_travel.sh --help.
# Needs libfaketime 0.9.12 or newer (pacman -S libfaketime; elsewhere see scripts/time_travel.py). Never touches ~/.curodav, port 8000 or a running server.
set -euo pipefail
cd "$(dirname "$0")"
uv run --quiet python scripts/build_static_bundle.py
exec uv run --quiet python scripts/time_travel.py "$@"
