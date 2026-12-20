#!/bin/bash
# scripts/check.sh (Ubuntu / cloud / CI). Same as CI: make lint test backtest.
set -u
cd "$(dirname "$0")/.." || exit 1
fail=()
make lint || fail+=("lint")
make test || fail+=("test")
make backtest || fail+=("backtest")
if [ ${#fail[@]} -gt 0 ]; then printf 'FAILED: %s\n' "${fail[@]}"; exit 1; fi
echo "All checks passed"
