#!/usr/bin/env bash
# Runs the tests a change needs (core tests plus the tests tied to the changed files), in parallel.
# ./check.sh --help lists the options.
set -euo pipefail
cd "$(dirname "$0")"
exec uv run --quiet python scripts/check.py "$@"
